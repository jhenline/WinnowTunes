"""Resolve a YouTube link to a local audio file the player can stream."""

from __future__ import annotations

import json
import os
import re
import select
import subprocess
import threading
import urllib.parse

from music_lib import ROOT

CACHE_DIR = os.path.join(ROOT, "cache", "youtube")
CACHE_LIMIT = 8
# Speakers cannot parse the index inside a multi-hour m4a file.
SPEAKER_STREAM_SECONDS = 3 * 60 * 60
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
PLAYABLE_EXTS = (".m4a", ".mp3")
SOURCE_EXTS = PLAYABLE_EXTS + (".webm", ".opus", ".ogg", ".aac", ".mp4", ".mka")
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
_FORMAT = "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio[ext=mp3]/bestaudio"
_lock = threading.Lock()


class YouTubeError(Exception):
    """The link was valid but the audio could not be prepared."""


def video_id_from_url(url: str) -> str:
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    host = parsed.netloc.lower().split(":")[0]
    if parsed.scheme not in ("http", "https") or host not in YOUTUBE_HOSTS:
        raise ValueError("Paste a YouTube link")
    video_id = ""
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    else:
        query = urllib.parse.parse_qs(parsed.query)
        if query.get("v"):
            video_id = query["v"][0]
        else:
            parts = [part for part in parsed.path.split("/") if part]
            if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
                video_id = parts[1]
    if not VIDEO_ID_RE.match(video_id):
        raise ValueError("That link does not name a video")
    return video_id


def speaker_stream_for(duration_secs: int | None) -> bool:
    return duration_secs is not None and duration_secs >= SPEAKER_STREAM_SECONDS


def cached(video_id: str) -> dict | None:
    if not VIDEO_ID_RE.match(video_id or ""):
        raise ValueError("Unknown video")
    with _lock:
        return _load_cached(video_id)


def media_path(video_id: str) -> str | None:
    if not VIDEO_ID_RE.match(video_id or ""):
        raise ValueError("Unknown video")
    for ext in PLAYABLE_EXTS:
        path = os.path.join(CACHE_DIR, video_id + ext)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None


def prepare_id(video_id: str) -> dict:
    """Download the video's audio by id, or return the cached file."""
    vid = (video_id or "").strip()
    if not VIDEO_ID_RE.match(vid):
        raise ValueError("Unknown video")
    return prepare(f"https://www.youtube.com/watch?v={vid}")


def search(query: str, limit: int = 15) -> list[dict]:
    """Return YouTube search hits (metadata only, no download)."""
    q = (query or "").strip()
    if not q:
        raise ValueError("Enter a search")
    if len(q) > 200:
        raise ValueError("Search is too long")
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 15
    limit = max(1, min(limit, 25))

    try:
        import yt_dlp
        from yt_dlp.utils import DownloadError
    except ImportError as exc:
        raise YouTubeError("yt-dlp is not installed") from exc

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "socket_timeout": 30,
        "retries": 2,
        "logger": _SilentLogger(),
    }
    url = f"ytsearch{limit}:{q}"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except DownloadError as exc:
        raise YouTubeError(_public_error(exc)) from exc
    except Exception as exc:
        raise YouTubeError(_public_error(exc)) from exc

    if not isinstance(info, dict):
        return []
    entries = info.get("entries") or []
    out: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        video_id = str(entry.get("id") or "").strip()
        if not VIDEO_ID_RE.match(video_id):
            continue
        status = str(entry.get("live_status") or "")
        if entry.get("is_live") or status in {"is_live", "is_upcoming"}:
            continue
        duration = _as_duration(entry.get("duration"))
        out.append(
            {
                "id": video_id,
                "title": _text(entry.get("title"), "YouTube"),
                "channel": _text(entry.get("channel") or entry.get("uploader"), ""),
                "duration_secs": duration,
            }
        )
    return out


def prepare(url: str) -> dict:
    """Download the video's audio, or return the cached file."""
    video_id = video_id_from_url(url)
    with _lock:
        os.makedirs(CACHE_DIR, exist_ok=True)
        cached = _load_cached(video_id)
        if cached:
            _touch(video_id, cached["ext"])
            _prune(video_id)
            return cached
        item = _download(video_id)
        _prune(video_id)
        return item


def _load_cached(video_id: str) -> dict | None:
    path = media_path(video_id)
    meta_path = os.path.join(CACHE_DIR, video_id + ".json")
    if not path or not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(meta, dict):
        return None
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    duration = _as_duration(meta.get("duration_secs"))
    return {
        "id": video_id,
        "title": str(meta.get("title") or "YouTube"),
        "channel": str(meta.get("channel") or ""),
        "duration_secs": duration,
        "ext": ext,
        "speaker_stream": speaker_stream_for(duration),
    }


def _download(video_id: str) -> dict:
    try:
        import yt_dlp
        from yt_dlp.utils import DownloadError
    except ImportError as exc:
        raise YouTubeError("yt-dlp is not installed") from exc

    watch = f"https://www.youtube.com/watch?v={video_id}"
    opts = {
        "format": _FORMAT,
        "outtmpl": os.path.join(CACHE_DIR, f"{video_id}.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "socket_timeout": 30,
        "retries": 3,
        "restrictfilenames": True,
        "overwrites": True,
        "logger": _SilentLogger(),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(watch, download=False)
            if not isinstance(info, dict):
                raise YouTubeError("YouTube returned nothing for this video")
            _reject_unplayable(info)
            info = ydl.extract_info(watch, download=True) or info
    except DownloadError as exc:
        _cleanup_partial(video_id)
        raise YouTubeError(_public_error(exc)) from exc
    except YouTubeError:
        _cleanup_partial(video_id)
        raise
    except Exception as exc:
        _cleanup_partial(video_id)
        raise YouTubeError(_public_error(exc)) from exc

    try:
        _reject_unplayable(info if isinstance(info, dict) else {})
        path = _find_source(video_id)
        if not path:
            raise YouTubeError("YouTube did not return an audio file")
        ext = os.path.splitext(path)[1].lower()
        if ext not in PLAYABLE_EXTS:
            path = _transcode_mp3(video_id, path)
            ext = ".mp3"
    except YouTubeError:
        _cleanup_partial(video_id)
        raise
    duration = _as_duration(info.get("duration") if isinstance(info, dict) else None)
    if duration is None:
        duration = _file_duration(path)
    item = {
        "id": video_id,
        "title": _text(info.get("title") if isinstance(info, dict) else "", "YouTube"),
        "channel": _text(
            (info.get("channel") or info.get("uploader")) if isinstance(info, dict) else "",
            "",
        ),
        "duration_secs": duration,
        "ext": ext.lstrip("."),
        "speaker_stream": speaker_stream_for(duration),
    }
    _write_meta(video_id, item)
    return item


def _reject_unplayable(info: dict) -> None:
    status = str(info.get("live_status") or "")
    if info.get("is_live") or status in {"is_live", "is_upcoming"}:
        raise YouTubeError("Live streams cannot be played")
    if info.get("_type") == "playlist" and not info.get("id"):
        raise YouTubeError("That link does not name a video")


def _find_source(video_id: str) -> str | None:
    for ext in SOURCE_EXTS:
        path = os.path.join(CACHE_DIR, video_id + ext)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None


def _transcode_mp3(video_id: str, source: str) -> str:
    dest = os.path.join(CACHE_DIR, video_id + ".mp3")
    tmp = dest + ".part"
    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                source,
                "-vn",
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "2",
                tmp,
            ],
            capture_output=True,
            timeout=900,
            check=False,
        )
    except FileNotFoundError as exc:
        raise YouTubeError("ffmpeg is required to convert this video's audio") from exc
    except subprocess.TimeoutExpired as exc:
        _remove_file(tmp)
        raise YouTubeError("Converting this video's audio took too long") from exc
    if result.returncode != 0 or not os.path.isfile(tmp) or os.path.getsize(tmp) == 0:
        _remove_file(tmp)
        raise YouTubeError("Could not convert this video's audio")
    os.replace(tmp, dest)
    if os.path.abspath(source) != os.path.abspath(dest):
        _remove_file(source)
    return dest


def _write_meta(video_id: str, item: dict) -> None:
    path = os.path.join(CACHE_DIR, video_id + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "title": item["title"],
                "channel": item["channel"],
                "duration_secs": item["duration_secs"],
                "speaker_stream": bool(item.get("speaker_stream")),
            },
            handle,
        )
        handle.write("\n")
    os.replace(tmp, path)


def _touch(video_id: str, ext: str) -> None:
    for path in (
        os.path.join(CACHE_DIR, f"{video_id}.{ext}"),
        os.path.join(CACHE_DIR, video_id + ".json"),
    ):
        try:
            os.utime(path, None)
        except OSError:
            pass


def _prune(keep_id: str) -> None:
    files: list[tuple[float, str]] = []
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return
    for name in names:
        stem, ext = os.path.splitext(name)
        if ext not in PLAYABLE_EXTS or not VIDEO_ID_RE.match(stem):
            continue
        path = os.path.join(CACHE_DIR, name)
        try:
            files.append((os.path.getmtime(path), stem))
        except OSError:
            continue
    files.sort()
    overflow = files[:-CACHE_LIMIT] if len(files) > CACHE_LIMIT else []
    for _, stem in overflow:
        if stem == keep_id:
            continue
        _remove_id(stem)


def _cleanup_partial(video_id: str) -> None:
    if media_path(video_id) and os.path.isfile(os.path.join(CACHE_DIR, video_id + ".json")):
        return
    _remove_id(video_id)


def _remove_id(video_id: str) -> None:
    if not VIDEO_ID_RE.match(video_id):
        return
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return
    prefix = video_id + "."
    for name in names:
        if name == video_id or name.startswith(prefix):
            _remove_file(os.path.join(CACHE_DIR, name))


def _remove_file(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _file_duration(path: str) -> int | None:
    try:
        from mutagen import File as MutagenFile
    except ImportError:
        return None
    try:
        audio = MutagenFile(path)
    except Exception:
        return None
    length = getattr(getattr(audio, "info", None), "length", None)
    return _as_duration(length)


def _as_duration(value) -> int | None:
    try:
        seconds = int(float(value))
    except (TypeError, ValueError):
        return None
    if seconds < 0:
        return None
    return seconds


def _text(value, fallback: str) -> str:
    text = str(value or "").strip()
    return text or fallback


def _public_error(exc: Exception) -> str:
    message = str(exc).strip()
    message = re.sub(r"^ERROR:\s*", "", message)
    first = message.splitlines()[0] if message else ""
    lowered = first.lower()
    if (
        "sign in" in lowered
        or "not a bot" in lowered
        or "age-restricted" in lowered
        or "confirm your age" in lowered
    ):
        return "This video requires a signed-in YouTube account"
    if "private video" in lowered:
        return "This video is private"
    if "unavailable" in lowered or "not available" in lowered:
        return "This video is unavailable"
    if not first:
        return "Could not download this video"
    return first[:240]


class _SilentLogger:
    def debug(self, msg):
        return None

    def info(self, msg):
        return None

    def warning(self, msg):
        return None

    def error(self, msg):
        return None


_stream_proc: subprocess.Popen | None = None
_stream_guard = threading.Lock()


def begin_speaker_stream(video_id: str, start: float = 0) -> subprocess.Popen:
    """Transcode the cached audio to MP3 on stdout. Replaces any stream already running."""
    global _stream_proc
    path = media_path(video_id)
    if not path:
        raise YouTubeError("Video not found")
    offset = max(0.0, float(start or 0))
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{offset:.1f}",
        "-re",
        "-i",
        path,
        "-vn",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "128k",
        "-f",
        "mp3",
        "pipe:1",
    ]
    with _stream_guard:
        _terminate_stream(_stream_proc)
        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError as exc:
            raise YouTubeError("ffmpeg is required to play this video on the speakers") from exc
        _stream_proc = proc
        return proc


def end_speaker_stream(proc: subprocess.Popen | None) -> None:
    """Stop this stream if it is still the active one, and always stop this process."""
    global _stream_proc
    with _stream_guard:
        if proc is not None and _stream_proc is proc:
            _stream_proc = None
        _terminate_stream(proc)


def stop_speaker_stream() -> None:
    global _stream_proc
    with _stream_guard:
        proc = _stream_proc
        _stream_proc = None
        _terminate_stream(proc)


def read_speaker_chunk(proc: subprocess.Popen) -> bytes | None:
    """Return the next MP3 bytes, b'' at end, or None if nothing arrived yet."""
    stream = proc.stdout
    if stream is None:
        return b""
    ready, _, _ = select.select([stream], [], [], 0.5)
    if not ready:
        if proc.poll() is not None:
            return b""
        return None
    data = stream.read(32768)
    return data if data else b""


def _terminate_stream(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
