"""Radio Browser search and saved stations."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from music_lib import ROOT

FAVORITES_FILE = os.path.join(ROOT, "radio_favorites.json")
RADIO_BROWSER = "https://de1.api.radio-browser.info"
USER_AGENT = "Coda/1.0"
NOW_PLAYING_TTL = 15.0
KDGL_STREAM = "https://live.amperwave.net/direct/alphacorporate-kdglfmaac-imc4"
KDGL_NOW_PLAYING = "https://api-nowplaying.amperwave.net/prt/nowplaying/2/3/4271/nowplaying.json"
_cache_lock = threading.Lock()
_track_cache: dict[str, tuple[float, dict | None]] = {}
_art_urls: dict[str, str] = {}
_art_cache: dict[str, tuple[str, bytes]] = {}

SEEDED = [
    {
        "id": "eagle969",
        "name": "96.9 The Eagle",
        "stream_url": "https://live.amperwave.net/direct/audacy-ksegfmaac-imc",
        "homepage": "https://www.audacy.com/stations/eagle969",
        "stationuuid": None,
        "codec": "AAC",
        "country": "United States",
        "hls": False,
    },
    {
        "id": "eagle1069",
        "name": "106.9 The Eagle",
        "stream_url": "https://live.amperwave.net/direct/alphacorporate-kdglfmaac-imc4",
        "homepage": "https://www.theeagle1069.com/",
        "stationuuid": None,
        "codec": "AAC",
        "country": "United States",
        "hls": False,
        "now_playing_url": KDGL_NOW_PLAYING,
    },
]


class RadioError(Exception):
    """Directory unreachable or station rejected."""


def _get_json(url: str, timeout: float = 8.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        raise RadioError(f"Radio directory HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise RadioError(f"Radio directory unreachable: {e.reason}") from e
    except TimeoutError as e:
        raise RadioError("Radio directory timed out") from e
    except json.JSONDecodeError as e:
        raise RadioError("Radio directory returned invalid data") from e


def stream_url(value: str) -> str:
    raw = (value or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid stream URL")
    return raw


def is_hls(url: str, flagged: bool = False) -> bool:
    if flagged:
        return True
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".m3u8")


def search(query: str, limit: int = 20) -> list[dict]:
    q = (query or "").strip()
    if not q:
        raise ValueError("Enter a station name")
    params = urllib.parse.urlencode(
        {
            "name": q[:80],
            "hidebroken": "true",
            "limit": str(max(1, min(limit, 30))),
            "order": "clickcount",
            "reverse": "true",
        }
    )
    data = _get_json(f"{RADIO_BROWSER}/json/stations/search?{params}")
    if not isinstance(data, list):
        raise RadioError("Radio directory returned invalid data")
    stations = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = (item.get("url_resolved") or item.get("url") or "").strip()
        if not url:
            continue
        try:
            url = stream_url(url)
        except ValueError:
            continue
        hls = is_hls(url, bool(item.get("hls")))
        stations.append(
            {
                "stationuuid": item.get("stationuuid") or None,
                "name": item.get("name") or "Station",
                "stream_url": url,
                "homepage": item.get("homepage") or "",
                "country": item.get("country") or "",
                "tags": item.get("tags") or "",
                "codec": item.get("codec") or "",
                "hls": hls,
            }
        )
    return stations


def register_click(stationuuid: str | None) -> None:
    """Tell Radio Browser a station was played. Failure does not block playback."""
    if not stationuuid:
        return
    safe = urllib.parse.quote(stationuuid, safe="")
    try:
        _get_json(f"{RADIO_BROWSER}/json/url/{safe}", timeout=6.0)
    except RadioError:
        return


def _read_favorites() -> list[dict]:
    try:
        with open(FAVORITES_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("stream_url")]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _write_favorites(items: list[dict]) -> None:
    tmp = FAVORITES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)
        f.write("\n")
    os.replace(tmp, FAVORITES_FILE)


def known_now_playing_url(favorite_id: str | None, stream: str) -> str | None:
    """Now-playing feed for a station we know, even if the favorite has no URL yet."""
    if favorite_id == "eagle1069" or stream == KDGL_STREAM:
        return KDGL_NOW_PLAYING
    return None


def _allowed_now_playing(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "api-nowplaying.amperwave.net"
        and parsed.path.startswith("/prt/nowplaying/")
        and parsed.path.endswith("/nowplaying.json")
    )


def _allowed_art(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme == "https" and parsed.netloc == "enrichment.amperwave.net" and parsed.path.startswith("/image/")


def _annotate(item: dict) -> dict:
    out = dict(item)
    known = known_now_playing_url(out.get("id"), out.get("stream_url") or "")
    stored = (out.get("now_playing_url") or "").strip()
    if known:
        out["now_playing_url"] = known
    elif stored and _allowed_now_playing(stored):
        out["now_playing_url"] = stored
    else:
        out.pop("now_playing_url", None)
    return out


def resolve_now_playing_url(stream: str) -> str | None:
    """Feed URL for a stream, from the saved station or the known KDGL mount."""
    for item in favorites():
        if item.get("stream_url") != stream:
            continue
        stored = (item.get("now_playing_url") or "").strip()
        if stored and _allowed_now_playing(stored):
            return stored
        break
    return known_now_playing_url(None, stream)


def favorites() -> list[dict]:
    if not os.path.exists(FAVORITES_FILE):
        seeded = [_annotate(dict(item)) for item in SEEDED]
        _write_favorites(seeded)
        return seeded
    raw = _read_favorites()
    items = [_annotate(item) for item in raw]
    if items != raw:
        _write_favorites(items)
    return items


def add_favorite(station: dict) -> dict:
    url = stream_url(station["stream_url"])
    items = favorites()
    uuid = station.get("stationuuid") or None
    for item in items:
        if uuid and item.get("stationuuid") == uuid:
            return item
        if item.get("stream_url") == url:
            return item
    saved = _annotate(
        {
            "id": os.urandom(4).hex(),
            "name": (station.get("name") or "Station").strip()[:120],
            "stream_url": url,
            "homepage": (station.get("homepage") or "").strip(),
            "stationuuid": uuid,
            "codec": station.get("codec") or "",
            "country": station.get("country") or "",
            "hls": is_hls(url, bool(station.get("hls"))),
            "now_playing_url": (station.get("now_playing_url") or "").strip(),
        }
    )
    items.append(saved)
    _write_favorites(items)
    return saved


def remove_favorite(favorite_id: str) -> None:
    items = favorites()
    kept = [item for item in items if item.get("id") != favorite_id]
    if len(kept) == len(items):
        raise ValueError("Favorite not found")
    _write_favorites(kept)


def _parse_performance(data: object) -> dict | None:
    if not isinstance(data, dict):
        raise RadioError("Now playing returned invalid data")
    items = data.get("performances")
    if not isinstance(items, list) or not items:
        return None
    item = items[0]
    if not isinstance(item, dict):
        return None
    artist = str(item.get("artist") or "").strip()
    title = str(item.get("title") or "").strip()
    if not artist and not title:
        return None
    image = str(item.get("mediumimage") or item.get("largeimage") or item.get("smallimage") or "").strip()
    if not _allowed_art(image):
        image = ""
    raw_id = item.get("id")
    performance_id = str(raw_id).strip() if raw_id is not None else ""
    if not performance_id.isdigit():
        performance_id = ""
    return {
        "performance_id": performance_id,
        "artist": artist,
        "title": title,
        "started_at": str(item.get("time") or "").strip(),
        "image_url": image,
    }


def fetch_now_playing(url: str) -> dict | None:
    """Current track from an Amperwave now-playing feed. None when the list is empty."""
    if not _allowed_now_playing(url):
        raise RadioError("Now playing source rejected")
    now = time.monotonic()
    with _cache_lock:
        cached = _track_cache.get(url)
        if cached and now - cached[0] < NOW_PLAYING_TTL:
            return cached[1]
    data = _get_json(url)
    track = _parse_performance(data)
    with _cache_lock:
        _track_cache[url] = (time.monotonic(), track)
        if track and track.get("performance_id") and track.get("image_url"):
            _art_urls[track["performance_id"]] = track["image_url"]
    return track


def _fetch_art(url: str) -> tuple[str, bytes]:
    if not _allowed_art(url):
        raise RadioError("Artwork host rejected")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            final = urllib.parse.urlparse(resp.geturl())
            if final.scheme != "https" or final.netloc not in {"enrichment.amperwave.net", "images.amperwave.net"}:
                raise RadioError("Artwork host rejected")
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";", 1)[0].strip().lower()
            if ctype not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
                raise RadioError("Artwork was not an image")
            body = resp.read(2_000_001)
    except urllib.error.HTTPError as e:
        raise RadioError(f"Artwork HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise RadioError(f"Artwork unreachable: {e.reason}") from e
    except TimeoutError as e:
        raise RadioError("Artwork timed out") from e
    if len(body) > 2_000_000:
        raise RadioError("Artwork was too large")
    if not body:
        raise RadioError("Artwork was empty")
    return ctype, body


def now_playing_art(performance_id: str) -> tuple[str, bytes]:
    """Image bytes for a track this process has already fetched."""
    safe = (performance_id or "").strip()
    if not safe.isdigit():
        raise ValueError("Unknown artwork")
    with _cache_lock:
        cached = _art_cache.get(safe)
        if cached:
            return cached
        url = _art_urls.get(safe, "")
    if not url:
        raise ValueError("Unknown artwork")
    ctype, body = _fetch_art(url)
    with _cache_lock:
        _art_cache[safe] = (ctype, body)
        while len(_art_cache) > 8:
            _art_cache.pop(next(iter(_art_cache)))
    return ctype, body
