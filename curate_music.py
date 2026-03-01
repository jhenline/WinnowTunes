#!/usr/bin/env python3
"""
Terminal music curator: play songs one at a time.
  k = keep song
  d = delete current song from disk, then next
  space = skip ahead 30 seconds (while playing)
  q = quit

  Playback: 10 seconds, skip 1 min, 10 seconds, ... (requires ffplay/ffmpeg).
  Progress is saved so you can resume later; kept songs are skipped on next run.

  Config: curate_config.json — set "auto_skip": false to play full songs instead of 10s/1min sampling.
"""

import json
import os
import sys
import select
import subprocess
import termios
import time
import tty

MUSIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music")
PROGRESS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "curate_progress.txt")
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "curate_config.json")
EXTENSIONS = (".mp3", ".flac")
PLAY_SECS = 10
SKIP_SECS = 60  # skip this much between 5-second listens


def load_config():
    """Load config from curate_config.json. Default: auto_skip=True."""
    defaults = {"auto_skip": True}
    if not os.path.isfile(CONFIG_FILE):
        return defaults
    try:
        with open(CONFIG_FILE, "r") as f:
            data = json.load(f)
        return {**defaults, **data}
    except (json.JSONDecodeError, OSError):
        return defaults


def get_songs():
    """Return sorted list of full paths to all .mp3 and .flac files."""
    songs = []
    for name in os.listdir(MUSIC_DIR):
        path = os.path.join(MUSIC_DIR, name)
        if os.path.isfile(path) and name.lower().endswith(EXTENSIONS):
            songs.append(path)
    return sorted(songs)


def load_kept_set():
    """Load set of full paths we've already kept (one path per line)."""
    kept = set()
    if os.path.isfile(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r") as f:
            for line in f:
                p = line.strip()
                if p and os.path.isfile(p):
                    kept.add(p)
    return kept


def save_kept_song(path):
    """Append one path to progress file."""
    with open(PROGRESS_FILE, "a") as f:
        f.write(path + "\n")


def rewrite_progress_file(kept_set):
    """Rewrite progress file with current kept set (e.g. after a delete)."""
    with open(PROGRESS_FILE, "w") as f:
        for p in sorted(kept_set):
            if os.path.isfile(p):
                f.write(p + "\n")


def have_ffplay():
    try:
        subprocess.run(["ffplay", "-version"], capture_output=True, timeout=2)
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


SKIP_AHEAD_SECS = 30


def play_segments(path, key_cb):
    """
    Play 10 sec, skip 1 min, 10 sec, ... until key_cb() returns non-None (or we run off the file).
    key_cb is called with short timeout; return value is the key if pressed else None.
    Space = skip ahead 30 sec and keep playing. Returns (key_or_none, did_finish_naturally).
    """
    start = 0
    while True:
        try:
            proc = subprocess.Popen(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", str(start), "-t", str(PLAY_SECS), path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return ("?", False)
        while proc.poll() is None:
            key = key_cb()
            if key is not None:
                proc.terminate()
                proc.wait()
                if key == " ":  # space = skip ahead 30 sec, keep playing
                    start += SKIP_AHEAD_SECS
                    break
                return (key, False)
        else:
            # segment finished normally; move to next window
            start += PLAY_SECS + SKIP_SECS
            if proc.returncode != 0:
                break
            continue
        # broke from inner loop due to space; play from new start
        continue
    return (None, True)


def play_whole(path, key_cb):
    """
    Play the full file (or from start offset). Poll for keys; space = skip ahead 30s.
    Returns (key_or_none, did_finish_naturally). Uses ffplay.
    """
    start = 0
    while True:
        try:
            # -ss before -i for fast seek; no -t so play to end
            proc = subprocess.Popen(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", str(start), path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return ("?", False)
        t0 = time.monotonic()
        while proc.poll() is None:
            key = key_cb()
            if key is not None:
                proc.terminate()
                proc.wait()
                if key == " ":
                    elapsed = int(time.monotonic() - t0)
                    start += elapsed + SKIP_AHEAD_SECS
                    break
                return (key, False)
        else:
            # finished normally
            return (None, True)
        continue


def key_pressed(timeout_sec=0.2):
    """Return one character from stdin if available, else None. Non-blocking."""
    if select.select([sys.stdin], [], [], timeout_sec)[0]:
        return sys.stdin.read(1)
    return None


def out(*args):
    """Print a line in raw terminal mode so it starts at column 0 (use \\r\\n)."""
    s = " ".join(str(a) for a in args)
    if s.startswith("\n"):
        s = "\r\n" + s[1:]
    else:
        s = "\r\n" + s
    sys.stdout.write(s + "\r\n")
    sys.stdout.flush()


def main():
    if not sys.stdin.isatty():
        print("Run this script in an interactive terminal (stdin must be a TTY).")
        sys.exit(1)

    songs = get_songs()
    if not songs:
        print("No .mp3 or .flac files found in", MUSIC_DIR)
        sys.exit(1)

    config = load_config()
    auto_skip = config.get("auto_skip", True)

    kept = load_kept_set()
    # Remove any kept paths that no longer exist (e.g. deleted elsewhere)
    kept = {p for p in kept if os.path.isfile(p)}
    total = len(songs)
    already_kept = sum(1 for p in songs if p in kept)
    if already_kept:
        print(f"Resuming: {already_kept} already kept, {total - already_kept} left to review.")
    if auto_skip:
        print(f"Playback: 10 sec, skip 1 min, repeat. [k] keep  [d] delete  [space] +30s  [q] quit")
    else:
        print(f"Playback: full song. [k] keep  [d] delete  [space] +30s  [q] quit")
    print(f"Config: auto_skip={auto_skip} (edit {os.path.basename(CONFIG_FILE)} to change)\n")

    use_ffplay = have_ffplay()
    if not use_ffplay:
        print("ffplay not found (install ffmpeg for sampling/full playback). Falling back to afplay (full song only).\n")

    # Raw terminal so we get keys immediately
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)

        index = 0
        while index < len(songs):
            path = songs[index]
            name = os.path.basename(path)
            if path in kept:
                index += 1
                continue

            out(f"\n[{index + 1}/{total}] {name}")
            out("  k=keep  d=delete  space=+30s  q=quit")

            if use_ffplay:
                def key_cb():
                    return key_pressed(0.15)

                if auto_skip:
                    key, finished = play_segments(path, key_cb)
                else:
                    key, finished = play_whole(path, key_cb)
                if key == "?":
                    out("\nffplay failed for this file. Skipping.")
                    index += 1
                    continue
            else:
                # Fallback: play whole song with afplay, poll for key
                try:
                    process = subprocess.Popen(
                        ["afplay", path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except FileNotFoundError:
                    out("\nafplay not found (macOS). Install ffmpeg or use macOS.")
                    break
                key = None
                while process.poll() is None:
                    k = key_pressed(0.15)
                    if k is not None:
                        key = k
                        process.terminate()
                        process.wait()
                        break
                if key is None and process.poll() is not None:
                    finished = True
                else:
                    finished = False

            if key in ("q", "Q", "\x03"):
                out("\nQuit.")
                return
            if key in ("d", "D"):
                try:
                    os.remove(path)
                    out(f"\n  Deleted: {name}")
                    kept.discard(path)
                    rewrite_progress_file(kept)
                except OSError as e:
                    out(f"\n  Error deleting: {e}")
                songs.pop(index)
                total = len(songs)
                continue
            # kept (k or finished)
            if key in ("k", "K") or key is None:
                kept.add(path)
                save_kept_song(path)
            index += 1

        out("\nDone. No more songs to review.")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


if __name__ == "__main__":
    main()
