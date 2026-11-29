#!/usr/bin/env python3
"""
Retag all tracks in music/ as one compilation album for Plex.

Orders tracks by original release year (songs_meta verified/high → MusicBrainz
cache/lookup → embedded originalyear/date). Writes album, album artist, disc,
track numbers, and year in place — no re-encode.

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
import os
import sys

from music_lib import (
    DEFAULT_ALBUM,
    DEFAULT_ALBUM_ARTIST,
    MUSIC_DIR,
    build_rename_filename,
    cache_key,
    get_songs,
    load_cache,
    load_meta,
    parse_track_number,
    parse_year,
    read_tags,
    save_cache,
    update_progress_paths,
    write_tags,
)
from year_lookup import MusicBrainzClient, resolve_year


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
        help="Skip MusicBrainz; use embedded years / songs_meta only",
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
    meta = load_meta()
    mb = MusicBrainzClient()
    use_mb = not args.no_musicbrainz
    total = len(songs)

    print(f"Album: {args.album}")
    print(f"Album artist: {args.album_artist}")
    print(f"Tracks: {total}")
    if use_mb:
        print("Year source: songs_meta (verified/high) → MusicBrainz → tags")
    else:
        print("Year source: songs_meta (verified/high) → embedded tags")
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
        year, source = resolve_year(artist, title, tags, cache, mb, use_mb, meta=meta)
        # reload meta if resolve_year saved suggestions
        if use_mb and not had_cache and key in cache:
            meta = load_meta()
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
    by_source: dict[str, int] = {}
    for r in resolved:
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1

    for i, r in enumerate(resolved, 1):
        year_disp = str(r["year"]) if r["year"] is not None else "????"
        print(f"{i:4d}/{total}  {year_disp}  [{r['source']:7s}]  {r['artist']} - {r['title']}")

    parts = " ".join(f"{k}={v}" for k, v in sorted(by_source.items()))
    print(f"\nYear sources: {parts}")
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
