#!/usr/bin/env python3
"""
Normalize volume of all .mp3 and .flac files in the music folder to a standard loudness.

Uses EBU R128 / LUFS (Loudness Units Full Scale), the same standard used by Spotify,
YouTube, and Apple Music. Target is -14 LUFS by default.

Requires: ffmpeg (with loudnorm filter) and ffprobe.

Usage:
  python3 normalize_volume.py           # normalize all tracks
  python3 normalize_volume.py --dry-run # list what would be done
"""

import argparse
import os
import subprocess
import sys
import tempfile

MUSIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music")
EXTENSIONS = (".mp3", ".flac")

# Target integrated loudness in LUFS. -14 is common for streaming; -16 for Apple Music.
TARGET_LUFS = -14
LRA = 11   # loudness range
TP = -1.0  # true peak (dBFS), -1 leaves small headroom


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


def probe_audio(path):
    """Return (codec_name, sample_rate, channels) or None on error."""
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,sample_rate,channels",
                "-of", "csv=p=0",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        parts = [p.strip() for p in out.stdout.strip().split(",") if p.strip()]
        if len(parts) < 3:
            return None
        codec, rate, ch = parts[0], parts[1], parts[2]
        return (codec, rate, ch)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def normalize_one(path, target_lufs, dry_run=False):
    """Normalize one file to target_lufs LUFS. Returns True on success."""
    info = probe_audio(path)
    if not info:
        print(f"  [skip] {os.path.basename(path)} (could not probe)", file=sys.stderr)
        return False

    codec, sample_rate, channels = info
    ext = os.path.splitext(path)[1].lower()

    if codec == "mp3":
        acodec = "libmp3lame"
        extra = ["-b:a", "320k"]
    elif codec == "flac":
        acodec = "flac"
        extra = []
    else:
        # keep same codec if possible
        acodec = codec
        extra = []

    filt = f"loudnorm=I={target_lufs}:LRA={LRA}:TP={TP}"
    temp_fd, temp_path = tempfile.mkstemp(suffix=ext, dir=MUSIC_DIR)
    os.close(temp_fd)
    try:
        cmd = [
            "ffmpeg", "-y", "-i", path,
            "-af", filt,
            "-ar", sample_rate,
            "-ac", channels,
            "-c:a", acodec,
            *extra,
            "-loglevel", "error", "-stats",
            temp_path,
        ]
        if dry_run:
            print(f"  would run: ffmpeg ... -af {filt} ... -> {os.path.basename(path)}")
            return True
        ret = subprocess.run(cmd, timeout=600)
        if ret.returncode != 0:
            print(f"  [fail] {os.path.basename(path)} (ffmpeg exited {ret.returncode})", file=sys.stderr)
            return False
        os.replace(temp_path, path)
        return True
    except subprocess.TimeoutExpired:
        print(f"  [fail] {os.path.basename(path)} (timeout)", file=sys.stderr)
        return False
    except Exception as e:
        print(f"  [fail] {os.path.basename(path)}: {e}", file=sys.stderr)
        return False
    finally:
        if os.path.isfile(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def main():
    parser = argparse.ArgumentParser(description="Normalize music volume to standard LUFS")
    parser.add_argument("--dry-run", action="store_true", help="Only list files, do not change")
    parser.add_argument("--lufs", type=float, default=TARGET_LUFS, help=f"Target LUFS (default: {TARGET_LUFS})")
    args = parser.parse_args()
    target_lufs = args.lufs

    songs = get_songs()
    if not songs:
        print(f"No .mp3 or .flac files found in {MUSIC_DIR}", file=sys.stderr)
        sys.exit(1)

    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        print("ffmpeg not found. Install ffmpeg to use this script.", file=sys.stderr)
        sys.exit(1)

    total = len(songs)
    print(f"Target loudness: {target_lufs} LUFS (EBU R128)")
    if args.dry_run:
        print(f"Dry run: would process {total} files\n")
    else:
        print(f"Processing {total} files...\n")

    ok = 0
    for i, path in enumerate(songs, 1):
        name = os.path.basename(path)
        print(f"[{i}/{total}] {name}")
        if normalize_one(path, target_lufs, dry_run=args.dry_run):
            ok += 1

    print(f"\nDone. {ok}/{total} OK.")
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()
