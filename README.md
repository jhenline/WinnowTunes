# WinnowTunes

<img src="assets/logo.png" width="300" alt="WinnowTunes" />

WinnowTunes helps you curate a large music folder and normalize volume across tracks. Put your `.mp3` and/or `.flac` files in a `music/` subfolder and use the curator to play, keep, or delete—then optionally normalize loudness so everything plays at a consistent level.

### Why this project?

I was going through a large folder of singles and needed a quick way to play them and either accept or delete them. Being able to play the songs in the terminal and press **k** to keep or **d** to delete from disk makes that process much faster than opening each file in a player and managing deletions by hand, loading the songs into another tool, etc. There is also an option so that every x seconds, the player will jump 30 seconds or you can press the spacebar to jump 30 seconds manually. This helps you identify whether or not you recognize/like the song. 

There is also a script to normalize the audio level so all tracks match when done. 

---

## 1. WinnowTunes curator (`curate_music.py`)

The main app: a terminal tool to go through songs one at a time—play, keep, or delete. Progress is saved so you can resume later.

### Requirements

- **Python 3**
- **ffplay** (from [ffmpeg](https://ffmpeg.org/); e.g. `brew install ffmpeg`) for 10s/1min sampling
- Run in an **interactive terminal** (real TTY)

### Usage

```bash
cd /path/to/music   # folder containing curate_music.py and music/
python3 curate_music.py
```

### Keys

| Key      | Action                                      |
|----------|---------------------------------------------|
| **k**    | Keep song (saved to progress, skip next run) |
| **d**    | Delete file from disk and go to next         |
| **space**| Skip ahead 30 seconds (while playing)       |
| **q**    | Quit                                        |

### Playback

- **With config default:** plays 10 seconds, skips 1 minute, plays 10 seconds, etc., so you can sample each track quickly.
- **Full song:** set `"auto_skip": false` in config (see below).

### Config: `curate_config.json`

Create in the same folder as `curate_music.py` to change behavior:

```json
{
  "auto_skip": true
}
```

- **`true`** (default) – 10 sec / skip 1 min / 10 sec sampling.
- **`false`** – play each song in full.

You can copy `curate_config.json.example` to `curate_config.json` and edit.

### Progress: `curate_progress.txt`

Lists paths of songs you’ve already kept. Those are skipped when you run WinnowTunes again. Do not edit while the app is running.

---

## 2. Volume normalizer (`normalize_volume.py`)

Normalizes loudness of all `.mp3` and `.flac` files in `music/` to a target LUFS (EBU R128), so playback volume is consistent.

### Requirements

- **Python 3**
- **ffmpeg** and **ffprobe** (e.g. `brew install ffmpeg`)

### Usage

```bash
cd /path/to/music
python3 normalize_volume.py              # normalize all tracks
python3 normalize_volume.py --dry-run    # show what would be done, no changes
python3 normalize_volume.py --lufs -16   # use -16 LUFS (Apple-style)
```

### Target loudness

- **-14 LUFS** (default) – Common for streaming (Spotify, YouTube). Slightly louder.
- **-16 LUFS** – Apple Music–style. Slightly quieter, more dynamic.

Files are re-encoded in place (MP3 at 320 kbps, FLAC lossless). Back up the `music/` folder if you want to keep originals.

---

## Folder layout

```
WinnowTunes/
├── README.md
├── curate_music.py          # WinnowTunes app
├── curate_config.json       # Optional: auto_skip on/off
├── curate_config.json.example
├── curate_progress.txt      # Progress (kept songs)
├── normalize_volume.py      # Volume normalizer
└── music/                   # Your .mp3 and .flac files
    ├── Song One.mp3
    └── ...
```

---

## Suggested workflow

1. **(Optional)** Normalize volume: `python3 normalize_volume.py` (consider `--dry-run` first).
2. Run WinnowTunes: `python3 curate_music.py` — keep (k) or delete (d); quit (q) anytime.
3. Run WinnowTunes again later; it will skip songs already kept and continue from the rest.
