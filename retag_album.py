#!/usr/bin/env python3
"""
Retag all tracks in music/ as one compilation album for Plex.

Orders tracks by original release year (MusicBrainz lookup, then embedded
originalyear/date fallback). Writes album, album artist, disc, track numbers,
and year in place — no re-encode.

Optional separate step: rename files from tags to
  NNN - Artist - Title - Year.ext

Requires: mutagen (pip install mutagen). Network needed for MusicBrainz lookups
(results cached in mb_year_cache.json).

Usage:
  python3 retag_album.py --dry-run
  python3 retag_album.py
  python3 retag_album.py --rename --dry-run
  python3 retag_album.py --rename
  python3 retag_album.py --album "My Album" --album-artist "Various Artists"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from mutagen.easyid3 import EasyID3
from mutagen.flac import FLAC
from mutagen.id3 import ID3, ID3NoHeaderError, TDOR, TORY, TCMP, TXXX

MUSIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music")
CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mb_year_cache.json")
PROGRESS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "curate_progress.txt")
EXTENSIONS = (".mp3", ".flac")
UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

DEFAULT_ALBUM = "Greatest Hits of 70s and 80s"
DEFAULT_ALBUM_ARTIST = "Various Artists"

MB_USER_AGENT = "WinnowTunes/1.0 (local; retag_album.py)"
MB_RATE_LIMIT_SECS = 1.1
YEAR_RE = re.compile(r"(19|20)\d{2}")

# Ensure EasyID3 keys we need are registered (idempotent if already present).
for _key, _frame in (
    ("albumartist", "TPE2"),
    ("discnumber", "TPOS"),
    ("date", "TDRC"),
):
    if _key not in EasyID3.valid_keys:
        EasyID3.RegisterTextKey(_key, _frame)


def get_songs():
    """Return sorted list of full paths to all .mp3 and .flac files."""
    if not os.path.isdir(MUSIC_DIR):
        return []
    songs = []
    for name in os.listdir(MUSIC_DIR):
        path = os.path.join(MUSIC_DIR, name)
        if os.path.isfile(path) and name.lower().endswith(EXTENSIONS):
            songs.append(path)
    return sorted(songs)


def load_cache():
    if not os.path.isfile(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, sort_keys=True)
        f.write("\n")


def cache_key(artist: str, title: str) -> str:
    return f"{artist.strip().lower()}|{title.strip().lower()}"


def parse_year(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if value is None:
        return None
    m = YEAR_RE.search(str(value))
    return int(m.group(0)) if m else None


def parse_artist_title_from_filename(path: str) -> tuple[str, str]:
    name = os.path.splitext(os.path.basename(path))[0]
    # Strip trailing " (1)" style duplicates
    name = re.sub(r"\s*\(\d+\)\s*$", "", name)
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
    # "42/805" or "42"
    head = text.split("/", 1)[0].strip()
    try:
        n = int(head)
    except ValueError:
        return None
    return n if n > 0 else None


def read_tags(path: str) -> dict:
    """Return artist, title, originalyear, date, tracknumber from file tags."""
    ext = os.path.splitext(path)[1].lower()
    artist = title = originalyear = date = tracknumber = None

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
                # originalyear is not in EasyID3; read from ID3 frames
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

    return {
        "artist": artist,
        "title": title,
        "originalyear": originalyear,
        "date": date,
        "tracknumber": tracknumber,
    }


def sanitize_filename_part(text: str) -> str:
    text = UNSAFE_FILENAME_RE.sub("-", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"-{2,}", "-", text)
    text = text.strip(" -")
    # Avoid leading dots (hidden files); keep trailing dots in names like "C.C."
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


def update_progress_paths(renames: list[tuple[str, str]]):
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


def rename_from_tags(*, dry_run: bool, force: bool = False) -> int:
    """
    Rename files using existing tags: NNN - Artist - Title - Year.ext
    Expects track numbers already written by a prior retag run.
    Returns process exit code.
    """
    songs = get_songs()
    if not songs:
        print(f"No .mp3 or .flac files found in {MUSIC_DIR}", file=sys.stderr)
        return 1

    total = len(songs)
    items = []
    missing_track = []
    for path in songs:
        tags = read_tags(path)
        track_num = parse_track_number(tags.get("tracknumber"))
        if track_num is None:
            missing_track.append(path)
            continue
        year = parse_year(tags.get("originalyear")) or parse_year(tags.get("date"))
        ext = os.path.splitext(path)[1]
        new_name = build_rename_filename(
            track_num=track_num,
            track_total=total,
            artist=tags["artist"],
            title=tags["title"],
            year=year,
            ext=ext,
        )
        new_path = os.path.join(MUSIC_DIR, new_name)
        items.append(
            {
                "path": path,
                "new_path": new_path,
                "track_num": track_num,
                "artist": tags["artist"],
                "title": tags["title"],
                "year": year,
            }
        )

    if missing_track:
        print(
            f"Error: {len(missing_track)} file(s) lack track numbers. "
            "Run retag (without --rename) first.",
            file=sys.stderr,
        )
        for path in missing_track[:10]:
            print(f"  - {os.path.basename(path)}", file=sys.stderr)
        if len(missing_track) > 10:
            print(f"  … and {len(missing_track) - 10} more", file=sys.stderr)
        return 1

    track_nums = [item["track_num"] for item in items]
    expected = set(range(1, total + 1))
    actual = set(track_nums)
    if len(track_nums) != len(actual) or actual != expected:
        print(
            "Error: track numbers are not a unique 1…N sequence for this folder.\n"
            "Run retag (without --rename) first so each file gets track 1/N … N/N.\n"
            "Or pass --force to rename anyway (duplicate numbers get (2), (3), …).",
            file=sys.stderr,
        )
        if not force:
            return 1
        print("Continuing because --force was set.\n", file=sys.stderr)

    items.sort(key=lambda x: (x["track_num"], x["path"]))

    # Disambiguate duplicate target names
    seen_targets: dict[str, int] = {}
    for item in items:
        target = item["new_path"]
        if target not in seen_targets:
            seen_targets[target] = 1
            continue
        seen_targets[target] += 1
        stem, ext = os.path.splitext(target)
        item["new_path"] = f"{stem} ({seen_targets[target]}){ext}"

    planned = []
    for item in items:
        old = item["path"]
        new = item["new_path"]
        if os.path.abspath(old) == os.path.abspath(new):
            continue
        planned.append((old, new, item))

    print(f"Rename step: {total} tracks → NNN - Artist - Title - Year.ext")
    if dry_run:
        print("Mode: dry-run (no renames)\n")
    else:
        print("Mode: rename files\n")

    if not planned:
        print("Nothing to rename; filenames already match tags.")
        return 0

    for old, new, item in planned:
        year_disp = str(item["year"]) if item["year"] is not None else "????"
        print(
            f"{item['track_num']:4d}/{total}  {year_disp}  "
            f"{os.path.basename(old)}\n"
            f"         -> {os.path.basename(new)}"
        )

    # Ensure no non-planned file already occupies a target
    planned_olds = {os.path.abspath(old) for old, _, _ in planned}
    for old, new, _ in planned:
        abs_new = os.path.abspath(new)
        if os.path.exists(abs_new) and abs_new not in planned_olds:
            print(
                f"Error: target already exists and is not being renamed away: "
                f"{os.path.basename(new)}",
                file=sys.stderr,
            )
            return 1

    if dry_run:
        print(f"\nDry run complete. Would rename {len(planned)} file(s).")
        print("Re-run with --rename (no --dry-run) to rename.")
        return 0

    # Two-phase rename avoids collisions when swapping names
    temps = []
    try:
        for i, (old, new, _) in enumerate(planned):
            ext = os.path.splitext(old)[1]
            temp = os.path.join(MUSIC_DIR, f".retag_rename_{i:04d}{ext}")
            if os.path.exists(temp):
                raise OSError(f"temp path exists: {temp}")
            os.rename(old, temp)
            temps.append((temp, new, old))
        applied = []
        for temp, new, old in temps:
            os.rename(temp, new)
            applied.append((old, new))
        update_progress_paths(applied)
    except OSError as e:
        print(f"Rename failed: {e}", file=sys.stderr)
        return 1

    print(f"\nDone. Renamed {len(planned)} file(s).")
    return 0


def tag_year_fallback(tags: dict) -> int | None:
    return parse_year(tags.get("originalyear")) or parse_year(tags.get("date"))


def normalize_mb_text(text: str) -> str:
    """Normalize punctuation that often breaks MusicBrainz search."""
    for src, dst in (
        ("\u2010", "-"),  # hyphen
        ("\u2011", "-"),  # non-breaking hyphen
        ("\u2012", "-"),
        ("\u2013", "-"),  # en dash
        ("\u2014", "-"),  # em dash
        ("\u2212", "-"),  # minus
        ("\u2018", "'"),
        ("\u2019", "'"),
        ("\u201c", '"'),
        ("\u201d", '"'),
        ("\u2026", "..."),
    ):
        text = text.replace(src, dst)
    return text


class MusicBrainzClient:
    def __init__(self):
        self._last_request = 0.0

    def _throttle(self):
        elapsed = time.monotonic() - self._last_request
        if elapsed < MB_RATE_LIMIT_SECS:
            time.sleep(MB_RATE_LIMIT_SECS - elapsed)

    def _get_json(self, url: str, retries: int = 5) -> dict | None:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": MB_USER_AGENT, "Accept": "application/json"},
        )
        delay = 2.0
        for attempt in range(retries):
            self._throttle()
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    self._last_request = time.monotonic()
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_request = time.monotonic()
                if e.code in (429, 503) and attempt < retries - 1:
                    time.sleep(delay)
                    delay = min(delay * 2, 30.0)
                    continue
                print(f"  [mb] HTTP {e.code}: {url}", file=sys.stderr)
                return None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                self._last_request = time.monotonic()
                if attempt < retries - 1:
                    time.sleep(delay)
                    delay = min(delay * 2, 30.0)
                    continue
                print(f"  [mb] request failed: {e}", file=sys.stderr)
                return None
        return None

    def earliest_year(self, artist: str, title: str) -> tuple[int | None, bool]:
        """Return (year, ok). ok is False on transport/API failure (do not cache)."""
        artist_q = normalize_mb_text(artist)
        title_q = normalize_mb_text(title)
        # Strip common remaster/remix suffixes for search
        title_q = re.sub(
            r"\s*\((?:remix|remaster|remastered|from .*?)\)\s*$",
            "",
            title_q,
            flags=re.IGNORECASE,
        ).strip()

        query = f'recording:"{title_q}" AND artist:"{artist_q}"'
        params = urllib.parse.urlencode(
            {"query": query, "fmt": "json", "limit": "100"}
        )
        url = f"https://musicbrainz.org/ws/2/recording/?{params}"
        data = self._get_json(url)
        if data is None:
            return None, False

        years = []
        for rec in data.get("recordings") or []:
            if int(rec.get("score") or 0) < 90:
                continue
            y = parse_year(rec.get("first-release-date"))
            if y is not None:
                years.append(y)
        return (min(years) if years else None), True


def resolve_year(
    artist: str,
    title: str,
    tags: dict,
    cache: dict,
    mb: MusicBrainzClient,
    use_mb: bool,
) -> tuple[int | None, str]:
    """Return (year, source) where source is mb|tag|missing."""
    key = cache_key(artist, title)
    if key in cache:
        cached = cache[key]
        if cached is None:
            # Previously looked up with no year — fall through to tags
            pass
        else:
            y = parse_year(cached)
            if y is not None:
                return y, "mb"

    if use_mb and key not in cache:
        y, ok = mb.earliest_year(artist, title)
        if ok:
            cache[key] = y
            if y is not None:
                return y, "mb"
        # On API failure, fall through to tags without caching

    y = tag_year_fallback(tags)
    if y is not None:
        return y, "tag"
    return None, "missing"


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
):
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

        # Compilation flag + original year via raw ID3
        id3 = ID3(path)
        id3.add(TCMP(encoding=3, text="1"))
        # Remove album/release MusicBrainz IDs so Plex won't rematch to other albums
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


def main():
    parser = argparse.ArgumentParser(
        description="Retag music/ as one Plex compilation album ordered by release year"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without writing tags or renaming",
    )
    parser.add_argument(
        "--rename",
        action="store_true",
        help="Separate step: rename files from tags to 'NNN - Artist - Title - Year.ext'",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="With --rename, allow renaming even if track numbers are not a unique 1…N sequence",
    )
    parser.add_argument("--album", default=DEFAULT_ALBUM, help=f"Album name (default: {DEFAULT_ALBUM})")
    parser.add_argument(
        "--album-artist",
        default=DEFAULT_ALBUM_ARTIST,
        help=f"Album artist (default: {DEFAULT_ALBUM_ARTIST})",
    )
    parser.add_argument(
        "--no-musicbrainz",
        action="store_true",
        help="Skip MusicBrainz; use embedded years only",
    )
    args = parser.parse_args()

    if args.rename:
        sys.exit(rename_from_tags(dry_run=args.dry_run, force=args.force))
    if args.force:
        print("--force only applies with --rename", file=sys.stderr)
        sys.exit(2)

    songs = get_songs()
    if not songs:
        print(f"No .mp3 or .flac files found in {MUSIC_DIR}", file=sys.stderr)
        sys.exit(1)

    cache = load_cache()
    mb = MusicBrainzClient()
    use_mb = not args.no_musicbrainz
    total = len(songs)

    print(f"Album: {args.album}")
    print(f"Album artist: {args.album_artist}")
    print(f"Tracks: {total}")
    if use_mb:
        print("Year source: MusicBrainz (cached) → originalyear/date tags")
    else:
        print("Year source: embedded originalyear/date tags only")
    if args.dry_run:
        print("Mode: dry-run (no writes)\n")
    else:
        print("Mode: write tags\n")

    resolved = []
    lookups_since_save = 0
    for i, path in enumerate(songs, 1):
        tags = read_tags(path)
        artist, title = tags["artist"], tags["title"]
        key = cache_key(artist, title)
        had_cache = key in cache
        year, source = resolve_year(artist, title, tags, cache, mb, use_mb)
        if use_mb and not had_cache and key in cache:
            lookups_since_save += 1
            print(
                f"  … MusicBrainz {i}/{total}: {artist} - {title} -> {year}",
                file=sys.stderr,
            )
            if lookups_since_save >= 25:
                save_cache(cache)
                lookups_since_save = 0

        resolved.append(
            {
                "path": path,
                "artist": artist,
                "title": title,
                "year": year,
                "source": source,
            }
        )

    if use_mb:
        save_cache(cache)

    def sort_key(item):
        y = item["year"] if item["year"] is not None else 9999
        return (y, item["artist"].lower(), item["title"].lower(), item["path"])

    resolved.sort(key=sort_key)

    missing = [r for r in resolved if r["source"] == "missing"]
    by_source = {"mb": 0, "tag": 0, "missing": 0}
    for r in resolved:
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1

    for i, r in enumerate(resolved, 1):
        year_disp = str(r["year"]) if r["year"] is not None else "????"
        print(f"{i:4d}/{total}  {year_disp}  [{r['source']:7s}]  {r['artist']} - {r['title']}")

    print(
        f"\nYear sources: mb={by_source.get('mb', 0)} "
        f"tag={by_source.get('tag', 0)} missing={by_source.get('missing', 0)}"
    )
    if missing:
        print(f"Missing year ({len(missing)}); sorted last:")
        for r in missing:
            print(f"  - {r['artist']} - {r['title']}")

    if args.dry_run:
        print("\nDry run complete. Re-run without --dry-run to write tags.")
        sys.exit(0)

    ok = 0
    for i, r in enumerate(resolved, 1):
        try:
            write_tags(
                r["path"],
                album=args.album,
                album_artist=args.album_artist,
                artist=r["artist"],
                title=r["title"],
                track_num=i,
                track_total=total,
                year=r["year"],
            )
            ok += 1
        except Exception as e:
            print(f"  [fail] {os.path.basename(r['path'])}: {e}", file=sys.stderr)

    print(f"\nDone. Wrote tags for {ok}/{total} files.")
    print("In Plex: Prefer local metadata, then rescan the library.")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
