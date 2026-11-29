# WinnowTunes

<img src="assets/logo.png" width="300" alt="WinnowTunes" />

WinnowTunes helps you curate a large music folder and normalize volume across tracks. Put your `.mp3` and/or `.flac` files in a `music/` subfolder and use the curator to play, keep, or delete—then optionally normalize loudness so everything plays at a consistent level.

### Why this project?

I was going through a large folder of singles and needed a quick way to play them and either accept or delete them. Being able to play the songs in the terminal and press **k** to keep or **d** to delete from disk makes that process much faster than opening each file in a player and managing deletions by hand, loading the songs into another tool, etc. There is also an option so that every x seconds, the player will jump 30 seconds or you can press the spacebar to jump 30 seconds manually. This helps you identify whether or not you recognize/like the song. 

There is also a script to normalize the audio level so all tracks match when done, and a retagger to turn the folder into one Plex compilation album ordered by release year.

---

## Setup

```bash
cd /path/to/music
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Use `.venv/bin/python` (or an activated venv) for `retag_album.py`. The curator and normalizer only need system Python and ffmpeg.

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

## 3. Year review UI (`webapp.py`)

Local web UI to browse every track, fix wrong years, mark them verified, and re-query **MusicBrainz + OpenAI** with confidence scoring.

### Requirements

- Same venv as retag: `pip install -r requirements.txt` (FastAPI, uvicorn, jinja2, mutagen, openai, python-dotenv)
- Optional but recommended: `OPENAI_API_KEY` in a gitignored `.env` in this folder (optional `OPENAI_MODEL`, default `gpt-4o-mini`)

```bash
# .env
OPENAI_API_KEY=sk-...
# OPENAI_MODEL=gpt-4o-mini
```

### Usage

```bash
cd /path/to/music
.venv/bin/python webapp.py
# open http://127.0.0.1:8765
```

Bind host/port via env (defaults: `127.0.0.1:8765`, reload on):

```bash
HOST=0.0.0.0 PORT=8765 RELOAD=0 .venv/bin/python webapp.py
```

### Run on a Debian / Ubuntu server

To keep the UI up 24/7 and open it from multiple machines, install on a always-on host. See **[deploy/README.md](deploy/README.md)** for clone/venv, `rsync` of `music/` + curation state, a **systemd** unit (`deploy/winnowtunes.service`), and optional **nginx** basic auth (`deploy/nginx-winnowtunes.conf`).

The app has **no built-in login** — use a trusted LAN, Tailscale/VPN, or reverse-proxy auth before exposing it beyond your network.

### What you can do

- Search / filter by confidence (`Needs review`, verified, high, medium, low, missing)
- Edit artist/title/year — writes **tags**, updates the filename, updates cache/meta, marks **verified**
- **Verify** accepts the current year without changing it
- **Play** previews the local file in the browser
- **Lookup** / **Lookup batch** query MusicBrainz **and** OpenAI:
  - If both agree on the year → **auto-apply** year + OpenAI artist/title to tags/filename and mark verified
  - If they disagree or only one has a year → update suggestions in `songs_meta.json` only (review in Edit)
  - Verified songs are skipped unless forced
- **Preview apply high** / **Apply high** writes remaining high-confidence suggestions and verifies them

### Confidence

| Value | Meaning |
|-------|---------|
| `verified` | You confirmed it, or MB+OpenAI agreed and auto-applied |
| `high` | MusicBrainz and OpenAI agree on the year |
| `medium` | Sources disagree, or only one source has a year |
| `low` | Tag/filename fallback or weak match |
| `missing` | No year found |

Verified entries in `songs_meta.json` are never auto-overwritten by lookups (unless force). `retag_album.py` prefers verified/high meta years before MusicBrainz.

---

## 4. Plex album retagger (`retag_album.py`)

Retags every track in `music/` as one compilation album so Plex can play them in order. Track numbers are assigned by **original release year** (oldest first). Tagging does not rename files; renaming is an optional second step.

### Requirements

- **Python 3** + **mutagen** (`pip install -r requirements.txt` in the venv above)
- Network access for [MusicBrainz](https://musicbrainz.org/) year lookups (first run ~1 request/sec; results cached in `mb_year_cache.json`)

### Usage

```bash
cd /path/to/music
.venv/bin/python retag_album.py --dry-run          # preview order + year source (meta/mb/tag/missing)
.venv/bin/python retag_album.py                    # write tags
.venv/bin/python retag_album.py --rename --dry-run # preview renames from tags
.venv/bin/python retag_album.py --rename           # rename files
```

Rename pattern: `001 - Survivor - Eye of the Tiger - 1982.mp3` (zero-padded track number from tags). Run **retag first**, then **`--rename`**. Rename refuses to run until tags have a unique `1…N` track sequence (use `--force` only if you know you want to override).

Optional flags:

- `--album "..."` / `--album-artist "..."` — override defaults (`Greatest Hits of 70s and 80s` / `Various Artists`)
- `--no-musicbrainz` — use songs_meta + embedded years only
- `--force` — with `--rename`, allow renaming even if track numbers are not unique `1…N`

Year resolution: `songs_meta` verified/high → MusicBrainz cache/lookup → embedded tags → missing (sorted last).

### Plex

1. Point a music library at the folder that contains these files (or their parent).
2. Turn on **Prefer local metadata** for that library (or unmatch tracks) so Plex does not rematch each song to its original album.
3. Rescan; you should see one album under **Various Artists** with sequential track numbers.

---

## Folder layout

```
WinnowTunes/
├── README.md
├── requirements.txt         # mutagen, fastapi, uvicorn, jinja2
├── curate_music.py          # Terminal curator
├── curate_config.json       # Optional: auto_skip on/off
├── curate_progress.txt      # Progress (kept songs)
├── normalize_volume.py      # Volume normalizer
├── music_lib.py             # Shared tags / meta helpers
├── year_lookup.py           # MusicBrainz + confidence
├── retag_album.py           # One-album retag for Plex
├── webapp.py                # Year review UI
├── templates/ / static/     # UI assets
├── deploy/                  # systemd + nginx for a Debian/Ubuntu host
├── mb_year_cache.json       # MusicBrainz year cache
├── songs_meta.json          # Confidence / verified years
└── music/                   # Your .mp3 and .flac files
```

---

## Suggested workflow

1. **(Optional)** Normalize volume: `python3 normalize_volume.py` (consider `--dry-run` first).
2. Run WinnowTunes: `python3 curate_music.py` — keep (k) or delete (d); quit (q) anytime.
3. Fix years in the UI: `.venv/bin/python webapp.py` → verify / correct → optional MB lookup batch.
4. For Plex as one album: `.venv/bin/python retag_album.py --dry-run`, then `.venv/bin/python retag_album.py`, then optionally `.venv/bin/python retag_album.py --rename`.
