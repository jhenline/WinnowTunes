"""
Shared helpers for Coda: tags, filenames, year cache, and songs_meta.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

from mutagen import File as MutagenFile
from mutagen.easyid3 import EasyID3
from mutagen.flac import FLAC
from mutagen.id3 import ID3, ID3NoHeaderError, TDOR, TORY, TCMP, TXXX

ROOT = os.path.dirname(os.path.abspath(__file__))
MUSIC_DIR = os.path.join(ROOT, "music")
CACHE_FILE = os.path.join(ROOT, "mb_year_cache.json")
META_FILE = os.path.join(ROOT, "songs_meta.json")
LIBRARY_INDEX_FILE = os.path.join(ROOT, "library_index.json")
INGESTED_PATHS_FILE = os.path.join(ROOT, "ingested_paths.json")
PROGRESS_FILE = os.path.join(ROOT, "curate_progress.txt")
EXTENSIONS = (".mp3", ".flac")
LIBRARY_INDEX_VERSION = 1
# Process-lifetime library index: path → {mtime_ns, size, tags, summary}
_library_index: dict | None = None
_library_index_dirty = False
_ingested_paths: set[str] | None = None
UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
YEAR_RE = re.compile(r"(19|20)\d{2}")
# NNN - Artist - Title - Year
RENAMED_NAME_RE = re.compile(
    r"^(\d+)\s*-\s*(.+?)\s*-\s*(.+?)\s*-\s*((?:19|20)\d{2}|\?{4})$"
)

DEFAULT_ALBUM = "Greatest Hits of 70s and 80s"
DEFAULT_ALBUM_ARTIST = "Various Artists"

CONFIDENCE_ORDER = {
    "missing": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "verified": 4,
}

# Ensure EasyID3 keys we need are registered (idempotent if already present).
for _key, _frame in (
    ("albumartist", "TPE2"),
    ("discnumber", "TPOS"),
    ("date", "TDRC"),
):
    if _key not in EasyID3.valid_keys:
        EasyID3.RegisterTextKey(_key, _frame)


def get_songs() -> list[str]:
    """Return sorted paths to every .mp3 and .flac file under music/, including album folders."""
    if not os.path.isdir(MUSIC_DIR):
        return []
    songs = []
    for dirpath, dirnames, filenames in os.walk(MUSIC_DIR):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        for name in filenames:
            if name.startswith("."):
                continue
            if name.lower().endswith(EXTENSIONS):
                songs.append(os.path.join(dirpath, name))
    return sorted(songs)


def is_nested_track(path: str) -> bool:
    """True when the file lives in a folder under music/ rather than directly in music/."""
    rel = os.path.relpath(os.path.abspath(path), MUSIC_DIR)
    return os.sep in rel


def folder_hints(path: str) -> tuple[str | None, str | None]:
    """Artist and album implied by an Artist/Album/track layout. Singles have neither."""
    rel = os.path.relpath(os.path.abspath(path), MUSIC_DIR)
    parts = rel.split(os.sep)
    if len(parts) >= 3:
        return parts[-3], parts[-2]
    if len(parts) == 2:
        return None, parts[-2]
    return None, None


_COLLECTION_DIR_RE = re.compile(r"^\d+\s+-\s+")


def collection_name(path: str) -> str | None:
    """Folder name of a numbered shelf such as '01 - Soundtracks'.

    Artist/Album folders are not shelves. A track anywhere under a top-level
    'NN - Name' directory belongs to that shelf. The folder is not the album credit.
    """
    rel = os.path.relpath(os.path.abspath(path), MUSIC_DIR)
    parts = rel.split(os.sep)
    if len(parts) < 3 or not _COLLECTION_DIR_RE.match(parts[0]):
        return None
    return parts[0]


def shelf_label(name: str) -> str:
    """'01 - Soundtracks' -> 'Soundtracks'."""
    stripped = _COLLECTION_DIR_RE.sub("", name or "", count=1).strip()
    return stripped or (name or "").strip()


def load_cache() -> dict:
    if not os.path.isfile(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_cache(cache: dict) -> None:
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, sort_keys=True)
        f.write("\n")


def load_meta() -> dict:
    if not os.path.isfile(META_FILE):
        return {}
    try:
        with open(META_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_meta(meta: dict) -> None:
    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, sort_keys=True)
        f.write("\n")


def cache_key(artist: str, title: str) -> str:
    return f"{artist.strip().lower()}|{title.strip().lower()}"


def song_id_for_path(path: str) -> str:
    """Stable id from the path relative to music/, so album tracks can share a filename."""
    rel = os.path.relpath(os.path.abspath(path), MUSIC_DIR)
    return hashlib.sha1(rel.encode("utf-8")).hexdigest()[:16]


def resolve_path_by_id(song_id: str) -> str | None:
    from catalog import path_for_id

    found = path_for_id(song_id)
    if found and os.path.isfile(found):
        return found
    for path in get_songs():
        if song_id_for_path(path) == song_id:
            return path
    return None


def parse_year(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if value is None:
        return None
    m = YEAR_RE.search(str(value))
    return int(m.group(0)) if m else None


def parse_renamed_filename(path: str) -> dict | None:
    """Parse 'NNN - Artist - Title - Year.ext' → parts, or None."""
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"\s*\(\d+\)\s*$", "", name)
    m = RENAMED_NAME_RE.match(name)
    if not m:
        return None
    track_s, artist, title, year_s = m.groups()
    year = None if year_s == "????" else int(year_s)
    return {
        "track_num": int(track_s),
        "artist": artist.strip(),
        "title": title.strip(),
        "year": year,
    }


def parse_artist_title_from_filename(path: str) -> tuple[str, str]:
    parsed = parse_renamed_filename(path)
    if parsed:
        return parsed["artist"], parsed["title"]
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"\s*\(\d+\)\s*$", "", name)
    name = re.sub(r"^\d{1,3}\s+", "", name)
    if " - " in name:
        artist, title = name.split(" - ", 1)
        return artist.strip(), title.strip()
    return "Unknown Artist", name.strip()


def _easy_get(audio, key: str) -> str | None:
    try:
        vals = audio.get(key)
    except ValueError:
        return None
    if not vals:
        return None
    return str(vals[0]).strip() or None


def parse_track_number(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    head = text.split("/", 1)[0].strip()
    try:
        n = int(head)
    except ValueError:
        return None
    return n if n > 0 else None


def read_audio_info(path: str) -> dict:
    """Return duration_secs, format, bitrate_kbps from the audio file."""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    duration_secs = None
    bitrate_kbps = None
    try:
        audio = MutagenFile(path)
        if audio is not None and getattr(audio, "info", None) is not None:
            length = getattr(audio.info, "length", None)
            if length is not None:
                duration_secs = float(length)
            bitrate = getattr(audio.info, "bitrate", None)
            if bitrate:
                bitrate_kbps = int(round(bitrate / 1000))
    except Exception as e:
        print(f"  [warn] could not read audio info: {os.path.basename(path)}: {e}", file=sys.stderr)
    return {
        "duration_secs": duration_secs,
        "format": ext or None,
        "bitrate_kbps": bitrate_kbps,
    }


def read_tags(path: str) -> dict:
    """Return artist, title, originalyear, date, tracknumber, genre from file tags."""
    ext = os.path.splitext(path)[1].lower()
    artist = title = originalyear = date = tracknumber = genre = None
    album = albumartist = discnumber = None

    try:
        if ext == ".mp3":
            try:
                audio = EasyID3(path)
            except ID3NoHeaderError:
                audio = None
            if audio is not None:
                artist = _easy_get(audio, "artist")
                title = _easy_get(audio, "title")
                date = _easy_get(audio, "date")
                tracknumber = _easy_get(audio, "tracknumber")
                genre = _easy_get(audio, "genre")
                album = _easy_get(audio, "album")
                albumartist = _easy_get(audio, "albumartist")
                discnumber = _easy_get(audio, "discnumber")
                try:
                    id3 = ID3(path)
                    for frame_id in ("TDOR", "TORY", "TYER"):
                        if frame_id in id3:
                            originalyear = str(id3[frame_id])
                            break
                except Exception:
                    pass
        elif ext == ".flac":
            audio = FLAC(path)
            artist = _easy_get(audio, "artist")
            title = _easy_get(audio, "title")
            date = _easy_get(audio, "date") or _easy_get(audio, "year")
            tracknumber = _easy_get(audio, "tracknumber")
            genre = _easy_get(audio, "genre")
            album = _easy_get(audio, "album")
            albumartist = _easy_get(audio, "albumartist")
            discnumber = _easy_get(audio, "discnumber")
            originalyear = (
                _easy_get(audio, "originalyear")
                or _easy_get(audio, "originaldate")
                or _easy_get(audio, "original date")
            )
    except Exception as e:
        print(f"  [warn] could not read tags: {os.path.basename(path)}: {e}", file=sys.stderr)

    if not artist or not title:
        fa, ft = parse_artist_title_from_filename(path)
        artist = artist or fa
        title = title or ft

    folder_artist, folder_album = folder_hints(path)
    album = album or folder_album
    shelf = collection_name(path)
    if not shelf:
        albumartist = albumartist or folder_artist or (artist if album else None)

    info = read_audio_info(path)
    return {
        "artist": artist,
        "title": title,
        "album": album or "",
        "albumartist": albumartist or "",
        "collection": shelf or "",
        "discnumber": discnumber,
        "originalyear": originalyear,
        "date": date,
        "tracknumber": tracknumber,
        "genre": genre or "",
        "duration_secs": info["duration_secs"],
        "format": info["format"],
        "bitrate_kbps": info["bitrate_kbps"],
    }


def sanitize_filename_part(text: str) -> str:
    text = UNSAFE_FILENAME_RE.sub("-", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"-{2,}", "-", text)
    text = text.strip(" -")
    text = text.lstrip(".")
    return text or "Unknown"


def build_rename_filename(
    *,
    track_num: int,
    track_total: int,
    artist: str,
    title: str,
    year: int | None,
    ext: str,
) -> str:
    width = max(2, len(str(track_total)))
    year_part = str(year) if year is not None else "????"
    name = (
        f"{track_num:0{width}d} - "
        f"{sanitize_filename_part(artist)} - "
        f"{sanitize_filename_part(title)} - "
        f"{year_part}"
    )
    if not ext.startswith("."):
        ext = "." + ext
    return name + ext.lower()


def update_progress_paths(renames: list[tuple[str, str]]) -> None:
    """Rewrite curate_progress.txt paths after renames (old -> new)."""
    if not os.path.isfile(PROGRESS_FILE) or not renames:
        return
    mapping = {old: new for old, new in renames}
    try:
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    changed = False
    out = []
    for line in lines:
        path = line.strip()
        if path in mapping:
            out.append(mapping[path])
            changed = True
        else:
            out.append(line)
    if not changed:
        return
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + ("\n" if out else ""))
    except OSError as e:
        print(f"  [warn] could not update {PROGRESS_FILE}: {e}", file=sys.stderr)


def tag_year_fallback(tags: dict) -> int | None:
    return parse_year(tags.get("originalyear")) or parse_year(tags.get("date"))


def filename_year(path: str) -> int | None:
    parsed = parse_renamed_filename(path)
    if parsed:
        return parsed["year"]
    return None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def initial_confidence_and_source(
    *,
    year: int | None,
    mb_year: int | None,
    in_mb_cache: bool,
    mb_cache_null: bool,
    has_tag_year: bool,
) -> tuple[str, str]:
    """Seed confidence/source from existing cache/tags before any UI verify."""
    if year is None:
        return "missing", "missing"
    if in_mb_cache and mb_year is not None:
        return "medium", "mb"
    if mb_cache_null:
        if has_tag_year:
            return "low", "tag"
        return "low", "filename"
    if has_tag_year:
        return "low", "tag"
    return "low", "filename"


def _hint_artist_title(path: str) -> tuple[str, str] | None:
    """Cheap artist/title from renamed filename or library index (no mutagen)."""
    parsed = parse_renamed_filename(path)
    if parsed:
        return parsed["artist"], parsed["title"]
    idx = _ensure_library_index()
    entry = (idx.get("entries") or {}).get(path)
    if entry:
        tags = entry.get("tags") or {}
        artist, title = tags.get("artist"), tags.get("title")
        if artist and title:
            return artist, title
        summary = entry.get("summary") or {}
        if summary.get("artist") and summary.get("title"):
            return summary["artist"], summary["title"]
    return None


def seed_meta_for_songs(paths: list[str] | None = None) -> dict:
    """
    Ensure songs_meta.json has an entry for every track.
    Only creates missing keys — never overwrites existing lookup/user meta.
    Skips mutagen when a filename/index hint already maps to an existing meta key.
    """
    meta = load_meta()
    cache = load_cache()
    paths = paths if paths is not None else get_songs()
    changed = False

    for path in paths:
        hint = _hint_artist_title(path)
        if hint is not None:
            key = cache_key(hint[0], hint[1])
            if key in meta:
                continue

        tags = read_tags(path)
        artist, title = tags["artist"], tags["title"]
        key = cache_key(artist, title)
        if key in meta:
            continue

        tag_y = tag_year_fallback(tags)
        file_y = filename_year(path)
        year = tag_y or file_y

        in_mb_cache = key in cache
        mb_cache_null = in_mb_cache and cache[key] is None
        mb_year = parse_year(cache[key]) if in_mb_cache and cache[key] is not None else None
        if mb_year is not None:
            year = mb_year

        confidence, source = initial_confidence_and_source(
            year=year,
            mb_year=mb_year,
            in_mb_cache=in_mb_cache,
            mb_cache_null=mb_cache_null,
            has_tag_year=tag_y is not None,
        )

        meta[key] = {
            "artist": artist,
            "title": title,
            "year": year,
            "confidence": confidence,
            "verified": False,
            "source": source,
            "notes": "",
            "candidates": [],
            "openai": None,
            "updated_at": utc_now_iso(),
        }
        changed = True

    if changed:
        save_meta(meta)
        invalidate_library_cache(meta_changed=True)
    return meta


def write_genre_tag(path: str, genre: str) -> None:
    """Write genre to MP3/FLAC tags. Blank genre clears the tag."""
    genre = (genre or "").strip()

    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        try:
            audio = EasyID3(path)
        except ID3NoHeaderError:
            audio = EasyID3()
            audio.save(path)
            audio = EasyID3(path)
        if genre:
            audio["genre"] = genre
        elif "genre" in audio:
            del audio["genre"]
        audio.save(path)
    elif ext == ".flac":
        audio = FLAC(path)
        if genre:
            audio["genre"] = [genre]
        elif "genre" in audio:
            del audio["genre"]
        audio.save()
    else:
        raise ValueError(f"unsupported extension: {ext}")


def apply_genre(path: str, genre: str, *, force: bool = False) -> dict:
    """
    Write genre to file tags when missing (or always if force).
    Blank genre with force=True clears the tag.
    Returns updated song_summary.
    """
    genre = (genre or "").strip()
    tags = read_tags(path)
    existing = (tags.get("genre") or "").strip()
    if existing == genre:
        return refresh_library_cache_entry(path)
    if existing and not force:
        return song_summary(path)
    if not genre and not force:
        return song_summary(path)

    write_genre_tag(path, genre)
    return refresh_library_cache_entry(path)


def write_year_tags(path: str, year: int | None) -> None:
    """Update only date/originalyear fields on an existing file."""
    ext = os.path.splitext(path)[1].lower()
    year_str = str(year) if year is not None else None

    if ext == ".mp3":
        try:
            audio = EasyID3(path)
        except ID3NoHeaderError:
            audio = EasyID3()
            audio.save(path)
            audio = EasyID3(path)
        if year_str:
            audio["date"] = year_str
        elif "date" in audio:
            del audio["date"]
        audio.save(path)

        id3 = ID3(path)
        for frame in list(id3.getall("TXXX")):
            if (frame.desc or "").lower() in ("originalyear", "originaldate", "original date"):
                id3.delall(frame.HashKey)
        id3.delall("TDOR")
        id3.delall("TORY")
        if year_str:
            id3.add(TDOR(encoding=3, text=year_str))
            id3.add(TORY(encoding=3, text=year_str))
            id3.add(TXXX(encoding=3, desc="originalyear", text=year_str))
        id3.save(path)

    elif ext == ".flac":
        audio = FLAC(path)
        if year_str:
            audio["date"] = [year_str]
            audio["originalyear"] = [year_str]
            audio["originaldate"] = [year_str]
        else:
            for k in ("date", "year", "originalyear", "originaldate", "original date"):
                if k in audio:
                    del audio[k]
        audio.save()
    else:
        raise ValueError(f"unsupported extension: {ext}")


def rename_year_in_filename(path: str, year: int | None) -> str:
    """
    Update trailing year in 'NNN - Artist - Title - Year.ext'.
    Returns new path (may equal old path). Updates progress file if renamed.
    """
    tags = read_tags(path)
    parsed = parse_renamed_filename(path)
    track_num = parse_track_number(tags.get("tracknumber"))
    if track_num is None and parsed:
        track_num = parsed["track_num"]
    artist = tags["artist"]
    title = tags["title"]
    if parsed:
        # Prefer current tags for names; keep track padding from filename
        pass
    return rename_metadata_filename(
        path,
        track_num=track_num or 0,
        artist=artist,
        title=title,
        year=year,
    )


def rename_metadata_filename(
    path: str,
    *,
    track_num: int,
    artist: str,
    title: str,
    year: int | None,
) -> str:
    """Rename to NNN - Artist - Title - Year.ext. Updates progress if renamed."""
    directory = os.path.dirname(path)
    ext = os.path.splitext(path)[1]
    total = max(track_num, len(get_songs()), 1)
    # Preserve zero-padding width from existing renamed filename when possible
    parsed = parse_renamed_filename(path)
    if parsed:
        width = len(str(parsed["track_num"]).zfill(3))
        # use width from original stem track part
        stem = os.path.splitext(os.path.basename(path))[0]
        m = RENAMED_NAME_RE.match(re.sub(r"\s*\(\d+\)\s*$", "", stem))
        if m:
            width = len(m.group(1))
        year_part = str(year) if year is not None else "????"
        new_name = (
            f"{track_num:0{width}d} - "
            f"{sanitize_filename_part(artist)} - "
            f"{sanitize_filename_part(title)} - "
            f"{year_part}{ext.lower()}"
        )
    else:
        new_name = build_rename_filename(
            track_num=max(track_num, 1),
            track_total=total,
            artist=artist,
            title=title,
            year=year,
            ext=ext,
        )
    new_path = os.path.join(directory, new_name)
    if os.path.abspath(new_path) == os.path.abspath(path):
        return path
    if os.path.exists(new_path):
        raise OSError(f"target already exists: {os.path.basename(new_path)}")
    os.rename(path, new_path)
    update_progress_paths([(path, new_path)])
    return new_path


def write_album_tags(
    path: str,
    *,
    album: str | None = None,
    album_artist: str | None = None,
) -> None:
    """Update album and album-artist tags. None leaves a field unchanged. Blank clears it."""
    ext = os.path.splitext(path)[1].lower()

    def _assign(audio, key: str, value: str | None, *, listed: bool) -> None:
        if value is None:
            return
        cleaned = value.strip()
        if cleaned:
            audio[key] = [cleaned] if listed else cleaned
        elif key in audio:
            del audio[key]

    if ext == ".mp3":
        try:
            audio = EasyID3(path)
        except ID3NoHeaderError:
            audio = EasyID3()
            audio.save(path)
            audio = EasyID3(path)
        _assign(audio, "album", album, listed=False)
        _assign(audio, "albumartist", album_artist, listed=False)
        audio.save(path)
    elif ext == ".flac":
        audio = FLAC(path)
        _assign(audio, "album", album, listed=True)
        _assign(audio, "albumartist", album_artist, listed=True)
        audio.save()
    else:
        raise ValueError(f"unsupported extension: {ext}")


def apply_album_track_metadata(
    path: str,
    *,
    album: str | None = None,
    album_artist: str | None = None,
    year: int | None = None,
    set_year: bool = False,
    genre: str | None = None,
    set_genre: bool = False,
) -> str:
    """Write shared album fields on one file without changing its track artist or title.

    A file already named 'NNN - Artist - Title - Year' gets that year updated in the
    filename. Any other filename is left alone.
    """
    if album is not None or album_artist is not None:
        write_album_tags(path, album=album, album_artist=album_artist)
    if set_year:
        write_year_tags(path, year)
        parsed = parse_renamed_filename(path)
        if parsed:
            path = rename_metadata_filename(
                path,
                track_num=parsed["track_num"],
                artist=parsed["artist"],
                title=parsed["title"],
                year=year,
            )
    if set_genre:
        write_genre_tag(path, genre or "")
    return path


def write_basic_tags(
    path: str,
    *,
    artist: str,
    title: str,
    year: int | None,
) -> None:
    """Update artist/title/year tags without changing album/track numbers."""
    ext = os.path.splitext(path)[1].lower()
    year_str = str(year) if year is not None else None

    if ext == ".mp3":
        try:
            audio = EasyID3(path)
        except ID3NoHeaderError:
            audio = EasyID3()
            audio.save(path)
            audio = EasyID3(path)
        audio["artist"] = artist
        audio["title"] = title
        if year_str:
            audio["date"] = year_str
        audio.save(path)
        write_year_tags(path, year)
    elif ext == ".flac":
        audio = FLAC(path)
        audio["artist"] = [artist]
        audio["title"] = [title]
        if year_str:
            audio["date"] = [year_str]
            audio["originalyear"] = [year_str]
            audio["originaldate"] = [year_str]
        audio.save()
    else:
        raise ValueError(f"unsupported extension: {ext}")


def apply_year_fix(
    path: str,
    *,
    year: int | None,
    verified: bool = True,
    source: str = "user",
    confidence: str | None = None,
    notes: str | None = None,
    candidates: list | None = None,
    openai: dict | None = None,
) -> dict:
    """Write year to tags + filename + mb cache + songs_meta."""
    tags = read_tags(path)
    return apply_metadata_fix(
        path,
        artist=tags["artist"],
        title=tags["title"],
        year=year,
        verified=verified,
        source=source,
        confidence=confidence,
        notes=notes,
        candidates=candidates,
        openai=openai,
    )


def apply_metadata_fix(
    path: str,
    *,
    artist: str,
    title: str,
    year: int | None,
    verified: bool = True,
    source: str = "user",
    confidence: str | None = None,
    notes: str | None = None,
    candidates: list | None = None,
    openai: dict | None = None,
    album: str | None = None,
    album_artist: str | None = None,
    genre: str | None = None,
) -> dict:
    """
    Write artist/title/year to tags + filename + mb cache + songs_meta.
    Returns updated song summary dict including new path/id.
    """
    old_tags = read_tags(path)
    old_key = cache_key(old_tags["artist"], old_tags["title"])
    new_key = cache_key(artist, title)

    track_num = parse_track_number(old_tags.get("tracknumber"))
    parsed = parse_renamed_filename(path)
    if track_num is None and parsed:
        track_num = parsed["track_num"]
    if track_num is None:
        track_num = 0

    write_basic_tags(path, artist=artist, title=title, year=year)
    new_path = rename_metadata_filename(
        path,
        track_num=track_num,
        artist=artist,
        title=title,
        year=year,
    )
    if album is not None or album_artist is not None:
        write_album_tags(new_path, album=album, album_artist=album_artist)
    if genre is not None:
        write_genre_tag(new_path, genre)

    cache = load_cache()
    cache[new_key] = year
    if old_key != new_key and old_key in cache:
        # Keep old cache entry; new key gets the applied year
        pass
    save_cache(cache)

    meta = load_meta()
    conf = confidence
    if conf is None:
        conf = "verified" if verified else "medium"

    entry = dict(meta.get(new_key) or meta.get(old_key) or {})
    entry.update(
        {
            "artist": artist,
            "title": title,
            "year": year,
            "confidence": conf,
            "verified": verified,
            "source": source,
            "updated_at": utc_now_iso(),
        }
    )
    if notes is not None:
        entry["notes"] = notes
    elif "notes" not in entry:
        entry["notes"] = ""
    if candidates is not None:
        entry["candidates"] = candidates
    elif "candidates" not in entry:
        entry["candidates"] = []
    if openai is not None:
        entry["openai"] = openai
    elif "openai" not in entry:
        entry["openai"] = None

    if old_key != new_key and old_key in meta:
        del meta[old_key]
    meta[new_key] = entry
    save_meta(meta)

    from catalog import get_track_rating_by_path, set_track_rating, set_track_verified, sync_catalog

    old_rating = get_track_rating_by_path(path)
    sync_catalog()
    set_track_verified(new_path, bool(verified) and year is not None)
    if old_rating is not None:
        set_track_rating(new_path, old_rating)

    return refresh_library_cache_entry(
        new_path, meta=meta, cache=cache, old_path=path if path != new_path else None
    )


def write_tags(
    path: str,
    *,
    album: str,
    album_artist: str,
    artist: str,
    title: str,
    track_num: int,
    track_total: int,
    year: int | None,
) -> None:
    ext = os.path.splitext(path)[1].lower()
    disc = "1/1"
    track = f"{track_num}/{track_total}"
    year_str = str(year) if year is not None else None

    if ext == ".mp3":
        try:
            audio = EasyID3(path)
        except ID3NoHeaderError:
            audio = EasyID3()
            audio.save(path)
            audio = EasyID3(path)

        audio["album"] = album
        audio["albumartist"] = album_artist
        audio["artist"] = artist
        audio["title"] = title
        audio["discnumber"] = disc
        audio["tracknumber"] = track
        if year_str:
            audio["date"] = year_str
        audio.save(path)

        id3 = ID3(path)
        id3.add(TCMP(encoding=3, text="1"))
        clear_txxx = {
            "musicbrainz album id",
            "musicbrainz album artist id",
            "musicbrainz release track id",
            "musicbrainz album release country",
            "musicbrainz album status",
            "musicbrainz album type",
            "musicbrainz releasetrackid",
            "musicbrainz release group id",
            "originalyear",
            "originaldate",
            "original date",
        }
        for frame in list(id3.getall("TXXX")):
            if (frame.desc or "").lower() in clear_txxx:
                id3.delall(frame.HashKey)
        id3.delall("UFID")
        if year_str:
            id3.delall("TDOR")
            id3.delall("TORY")
            id3.add(TDOR(encoding=3, text=year_str))
            id3.add(TORY(encoding=3, text=year_str))
            id3.add(TXXX(encoding=3, desc="originalyear", text=year_str))
        id3.save(path)

    elif ext == ".flac":
        audio = FLAC(path)
        for key in list(audio.keys()):
            kl = key.lower()
            if kl.startswith("musicbrainz") and "artist" not in kl:
                del audio[key]
            elif kl in (
                "musicbrainz_albumid",
                "musicbrainz_albumartistid",
                "musicbrainz_releasegroupid",
                "musicbrainz_releasetrackid",
                "musicbrainz_trackid",
            ):
                del audio[key]
        audio["album"] = [album]
        audio["albumartist"] = [album_artist]
        audio["artist"] = [artist]
        audio["title"] = [title]
        audio["discnumber"] = [disc]
        audio["tracknumber"] = [track]
        audio["compilation"] = ["1"]
        if year_str:
            audio["date"] = [year_str]
            audio["originalyear"] = [year_str]
            audio["originaldate"] = [year_str]
        audio.save()
    else:
        raise ValueError(f"unsupported extension: {ext}")


def _summary_collection(tags: dict) -> str:
    raw = (tags.get("collection") or "").strip()
    if not raw:
        return ""
    if _COLLECTION_DIR_RE.match(raw):
        return shelf_label(raw)
    return raw


def _summary_album_credit(tags: dict) -> str:
    raw = (tags.get("collection") or "").strip()
    if raw and _COLLECTION_DIR_RE.match(raw):
        return tags.get("albumartist") or ""
    if raw:
        return tags.get("album_artist_credit") or ""
    return ""


def _summary_album_artist(tags: dict) -> str:
    collection = _summary_collection(tags)
    if collection:
        return collection
    return tags.get("albumartist") or ""


def build_song_summary(
    path: str,
    tags: dict,
    *,
    meta: dict | None = None,
    cache: dict | None = None,
) -> dict:
    """Build a UI/API-friendly song dict from already-read tags."""
    if meta is None:
        meta = load_meta()
    if cache is None:
        cache = load_cache()

    artist, title = tags["artist"], tags["title"]
    key = cache_key(artist, title)
    entry = meta.get(key, {})

    tag_y = tag_year_fallback(tags)
    file_y = filename_year(path)
    year = entry.get("year")
    if year is None:
        if key in cache and cache[key] is not None:
            year = parse_year(cache[key])
        year = year or tag_y or file_y

    confidence = entry.get("confidence")
    source = entry.get("source")
    meta_verified = bool(entry.get("verified", False))
    if "verified" in tags:
        verified = bool(tags.get("verified")) or meta_verified
    else:
        verified = meta_verified
    if verified:
        confidence = "verified"
        source = source or "user"
    elif confidence == "verified" or not confidence:
        if key in cache and cache[key] is not None:
            confidence = "medium"
            source = source or "mb"
        elif year is None:
            confidence = "missing"
            source = source or "missing"
        else:
            confidence = "low"
            source = source or ("tag" if tag_y else "filename")

    track_num = parse_track_number(tags.get("tracknumber"))
    parsed = parse_renamed_filename(path)
    if track_num is None and parsed:
        track_num = parsed["track_num"]

    return {
        "id": song_id_for_path(path),
        "path": path,
        "filename": os.path.basename(path),
        "artist": artist,
        "title": title,
        "album": tags.get("album") or "",
        "album_id": tags.get("album_id"),
        "artist_id": tags.get("artist_id"),
        "cover": tags.get("cover"),
        "album_artist": _summary_album_artist(tags),
        "album_artist_credit": _summary_album_credit(tags),
        "collection": _summary_collection(tags),
        "album_artist_id": tags.get("album_artist_id"),
        "disc": parse_track_number(tags.get("discnumber")),
        "year": year,
        "track_num": track_num,
        "genre": tags.get("genre") or "",
        "duration_secs": tags.get("duration_secs"),
        "format": tags.get("format"),
        "bitrate_kbps": tags.get("bitrate_kbps"),
        "confidence": confidence,
        "verified": verified,
        "source": source or "missing",
        "notes": entry.get("notes", ""),
        "candidates": entry.get("candidates", []),
        "openai": entry.get("openai"),
        "updated_at": entry.get("updated_at"),
        "meta_key": key,
        "rating": tags.get("rating") if tags.get("rating") in ("dislike", "like", "love") else None,
    }


def song_summary(path: str, *, meta: dict | None = None, cache: dict | None = None) -> dict:
    """Build a UI/API-friendly song dict (reads tags from disk)."""
    from catalog import get_track_rating_by_path

    summary = build_song_summary(path, read_tags(path), meta=meta, cache=cache)
    summary["rating"] = get_track_rating_by_path(path)
    return summary


def _file_mtime_ns(path: str) -> int | None:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def _file_stat(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def _empty_library_index() -> dict:
    return {
        "version": LIBRARY_INDEX_VERSION,
        "meta_mtime_ns": None,
        "year_cache_mtime_ns": None,
        "entries": {},
    }


def _load_library_index_disk() -> dict:
    if not os.path.isfile(LIBRARY_INDEX_FILE):
        return _empty_library_index()
    try:
        with open(LIBRARY_INDEX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or data.get("version") != LIBRARY_INDEX_VERSION:
            return _empty_library_index()
        data.setdefault("entries", {})
        return data
    except (json.JSONDecodeError, OSError):
        return _empty_library_index()


def _save_library_index_disk(index: dict) -> None:
    tmp = LIBRARY_INDEX_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, LIBRARY_INDEX_FILE)


def _ensure_library_index() -> dict:
    global _library_index
    if _library_index is None:
        _library_index = _load_library_index_disk()
    return _library_index


def invalidate_library_cache(
    path: str | None = None,
    *,
    old_path: str | None = None,
    meta_changed: bool = False,
) -> None:
    """Drop cached entries so the next list rebuilds them."""
    global _library_index, _library_index_dirty
    idx = _ensure_library_index()
    entries = idx.setdefault("entries", {})
    if old_path and old_path in entries:
        del entries[old_path]
        _library_index_dirty = True
    if path and path in entries:
        del entries[path]
        _library_index_dirty = True
    if path is None and old_path is None and not meta_changed:
        _library_index = _empty_library_index()
        _library_index_dirty = True
    if meta_changed:
        # Force summary rebuild from stored tags on next get_library_summaries
        idx["meta_mtime_ns"] = None
        idx["year_cache_mtime_ns"] = None
        _library_index_dirty = True


def refresh_library_cache_entry(
    path: str,
    *,
    meta: dict | None = None,
    cache: dict | None = None,
    old_path: str | None = None,
) -> dict:
    """Re-read one file into the library index and return its summary."""
    global _library_index_dirty
    idx = _ensure_library_index()
    entries = idx.setdefault("entries", {})
    if old_path and old_path != path and old_path in entries:
        del entries[old_path]
    tags = read_tags(path)
    summary = build_song_summary(path, tags, meta=meta, cache=cache)
    st = _file_stat(path)
    entries[path] = {
        "mtime_ns": st[0] if st else None,
        "size": st[1] if st else None,
        "tags": tags,
        "summary": summary,
    }
    _library_index_dirty = True
    return summary


def _bootstrap_ingested_paths() -> set[str]:
    """
    First-run ingested set: tracks already using the curated rename pattern
    `NNN - Artist - Title - Year.ext`. Raw/unnormalized drops stay pending so
    Rescan can still ingest them after the UI has listed them.
    """
    ingested: set[str] = set()
    for path in get_songs():
        if parse_renamed_filename(path):
            ingested.add(os.path.abspath(path))
            ingested.add(path)
    return ingested


def load_ingested_paths() -> set[str]:
    global _ingested_paths
    if _ingested_paths is not None:
        return _ingested_paths
    if not os.path.isfile(INGESTED_PATHS_FILE):
        _ingested_paths = _bootstrap_ingested_paths()
        save_ingested_paths(_ingested_paths)
        return _ingested_paths
    try:
        with open(INGESTED_PATHS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        paths = data.get("paths") if isinstance(data, dict) else data
        _ingested_paths = {str(p) for p in (paths or []) if p}
    except (json.JSONDecodeError, OSError):
        _ingested_paths = _bootstrap_ingested_paths()
        save_ingested_paths(_ingested_paths)
    return _ingested_paths


def save_ingested_paths(paths: set[str] | None = None) -> None:
    global _ingested_paths
    if paths is not None:
        _ingested_paths = set(paths)
    current = load_ingested_paths()
    payload = {"paths": sorted(current)}
    tmp = INGESTED_PATHS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    os.replace(tmp, INGESTED_PATHS_FILE)


def mark_paths_ingested(paths: list[str]) -> None:
    """Record that these files have been through Rescan/Ingest."""
    ingested = load_ingested_paths()
    before = len(ingested)
    for path in paths:
        if path:
            ingested.add(os.path.abspath(path))
            ingested.add(path)
    if len(ingested) != before:
        save_ingested_paths(ingested)


def list_new_song_paths() -> list[str]:
    """
    Paths under music/ that have not been through Rescan/Ingest yet.

    Separate from library_index: merely appearing in the UI (listing) does not
    mark a file ingested, so Rescan can still find recently dropped tracks.
    """
    ingested = load_ingested_paths()
    out = []
    for path in get_songs():
        abs_path = os.path.abspath(path)
        if abs_path not in ingested and path not in ingested:
            out.append(path)
    return out


def find_duplicate_paths(new_paths: list[str]) -> list[dict]:
    """
    Among new_paths, find files whose normalized artist|title already exists
    on an indexed library track. Returns warning dicts (does not delete).
    """
    from csv_match import normalize_name  # local import avoids cycles at module load

    if not new_paths:
        return []

    new_set = {os.path.abspath(path) for path in new_paths}
    key_to_existing: dict[str, str] = {}
    for summary in get_library_summaries():
        path = summary.get("path") or ""
        if os.path.abspath(path) in new_set:
            continue
        artist = summary.get("artist") or ""
        title = summary.get("title") or ""
        key = f"{normalize_name(artist)}|{normalize_name(title)}"
        if key and key != "|":
            key_to_existing.setdefault(key, path)

    dupes = []
    for path in new_paths:
        tags = read_tags(path)
        artist = tags.get("artist") or ""
        title = tags.get("title") or ""
        key = f"{normalize_name(artist)}|{normalize_name(title)}"
        existing = key_to_existing.get(key)
        if not existing:
            continue
        dupes.append(
            {
                "path": path,
                "artist": artist,
                "title": title,
                "existing_path": existing,
                "existing_filename": os.path.basename(existing),
                "filename": os.path.basename(path),
            }
        )
    return dupes


def get_library_summaries(*, force: bool = False) -> list[dict]:
    """Return song summaries for every track in the SQLite catalog."""
    from catalog import iter_track_tags, sync_catalog

    sync_catalog(force=force)
    meta = load_meta()
    year_cache = load_cache()
    return [
        build_song_summary(path, tags, meta=meta, cache=year_cache)
        for path, tags in iter_track_tags()
    ]
