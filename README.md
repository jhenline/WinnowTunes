# Coda

Coda is a local player for a folder of `.mp3` and `.flac` files. Open it in a browser to browse artists and albums, queue tracks, and play them on this machine or on UP2STREAM speakers. It can also play internet radio and control a Yamaha RX-V673. The same UI can look up and fix years and genres.

Audio files in `music/` stay the source of truth. Coda keeps a SQLite index of artists, albums, genres, and tracks in `catalog.sqlite`, rebuilt from tags when the library changes.

---

## Setup

```bash
cd /path/to/coda
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdir -p music
cp .env.example .env
```

Put your audio files in `music/`. Year lookups that use OpenAI need `OPENAI_API_KEY` in `.env` (optional `OPENAI_MODEL`, default `gpt-4o-mini`). MusicBrainz lookups and genre fill work without it.

ffmpeg is needed for the command-line curator, the volume normalizer, and YouTube audio that is not already m4a or mp3.

---

## Run

```bash
.venv/bin/python webapp.py
# open http://127.0.0.1:8765
```

Bind host and port with env vars (defaults: `127.0.0.1:8765`, reload on):

```bash
HOST=0.0.0.0 PORT=8765 RELOAD=0 .venv/bin/python webapp.py
```

To keep it running on a Debian or Ubuntu host, see **[deploy/README.md](deploy/README.md)** for the systemd unit and optional nginx basic auth.

Coda has **no built-in login**. Use a trusted LAN, Tailscale/VPN, or reverse-proxy auth before exposing it beyond your network.

---

## Player

Choose **Output** before you play.

- **Browser** plays on this page.
- **UP2STREAM** plays on the checked Linkplay / Arylic speakers. Add each speaker by name and IP; the list is stored in `player_config.json`. Each speaker has its own volume and mute.
- With two or more speakers checked, they play in sync. The host is the speaker at `DEFAULT_SYNC_HOST` in `webapp.py` when that speaker is checked; otherwise it is the saved group host.

### Local music

Browse by **Artist**, **Album**, or **Tracks**. Search by artist, title, album, or genre. Filter by year confidence, sort the table, and show or hide columns.

- **Play** starts a song. **Queue** adds it.
- **Play all** and **Shuffle all** replace the queue with the songs currently shown and start the first one.
- The player bar stays available when the library is collapsed: pause, next, stop, seek, and the queue.

### Radio

Search [Radio Browser](https://www.radio-browser.info/) by station name and save favorites in `radio_favorites.json`. Starting a station stops the current song. Stopping the station does not resume the queue. HLS stations play in the browser only.

### Receiver

The options menu talks to a Yamaha RX-V673 at `HOST` in `yamaha.py`. It can turn the main zone on or put it in standby, pick an input, and switch between 2 Channel Stereo and 7 Channel Stereo. Playback does not turn the receiver on by itself. Choosing an input while the zone is in standby does power it on.

---

## Library tools

These live in the options menu.

| Action | What it does |
|--------|----------------|
| **Library stats** | Artist, album, and track counts, year-confidence totals, and most-played tracks and artists |
| **Fix tags** | Shows year editing, Verify, Edit, and Lookup on each track |
| **Lookup batch** | Asks MusicBrainz and OpenAI for the next N unverified songs (Batch size). Does not walk the whole library in one click |
| **Fill genres** | Writes MusicBrainz genres for the next N songs. Blanks and leftover junk tags go first. No OpenAI |
| **Rescan / Ingest** | Picks up files not yet processed (year lookup and genre) |
| **Match CSV** | Upload `artist,song_title` rows and download the ones found in the library |
| **Apply high** / **Preview apply high** | Writes remaining high-confidence year suggestions into tags and filenames, then marks them verified |

**Edit** writes artist, title, and year to the tags and filename, updates the cache, and marks the song verified. **Verify** accepts the current year without changing it.

**Lookup** queries MusicBrainz and OpenAI:

- If both agree on the year, Coda writes the year and the OpenAI artist/title, then marks the song verified.
- If they disagree, or only one has a year, the suggestion stays in `songs_meta.json` for review.
- Verified songs are skipped unless the lookup is forced.

### Confidence

| Value | Meaning |
|-------|---------|
| `verified` | You confirmed it, or MusicBrainz and OpenAI agreed and it was applied |
| `high` | MusicBrainz and OpenAI agree on the year |
| `medium` | The sources disagree, or only one source has a year |
| `low` | Tag or filename fallback, or a weak match |
| `missing` | No year found |

Verified entries in `songs_meta.json` are not overwritten by later lookups unless you force them.

---

## Command-line tools

These are separate from the player.

### Curator (`curate_music.py`)

Play songs one at a time in a terminal and keep or delete them. Needs **ffplay** and an interactive terminal.

```bash
python3 curate_music.py
```

| Key | Action |
|-----|--------|
| **k** | Keep (saved in `curate_progress.txt`, skipped next run) |
| **d** | Delete the file and go to the next song |
| **space** | Skip ahead 30 seconds |
| **q** | Quit |

With `"auto_skip": true` in `curate_config.json` (the default), each track is sampled: 10 seconds, skip 1 minute, 10 seconds. Set it to `false` to play the whole song. Copy `curate_config.json.example` to `curate_config.json` to change it.

### Volume normalizer (`normalize_volume.py`)

Rewrites every `.mp3` and `.flac` in `music/` to a target LUFS (EBU R128) so playback level is consistent. Needs **ffmpeg** and **ffprobe**. Files are re-encoded in place (MP3 at 320 kbps, FLAC lossless).

```bash
python3 normalize_volume.py              # -14 LUFS
python3 normalize_volume.py --dry-run
python3 normalize_volume.py --lufs -16   # quieter, Apple-style
```

### Plex album retagger (`retag_album.py`)

Retags every track as one compilation album, ordered by original release year, so Plex can play them in sequence. Tagging does not rename files.

```bash
.venv/bin/python retag_album.py --dry-run
.venv/bin/python retag_album.py
.venv/bin/python retag_album.py --rename --dry-run
.venv/bin/python retag_album.py --rename
```

Rename pattern: `001 - Survivor - Eye of the Tiger - 1982.mp3`. Run retag first, then `--rename`. Optional: `--album`, `--album-artist`, `--no-musicbrainz`, `--force`.

Year resolution: verified or high `songs_meta` → MusicBrainz cache or lookup → embedded tags → missing (sorted last).

In Plex, point a library at the folder, turn on **Prefer local metadata**, and rescan.

---

## Folder layout

```
Coda/
├── README.md
├── requirements.txt
├── webapp.py                # Player and library UI
├── catalog.py               # SQLite artist / album / track index
├── music_lib.py             # Tags and metadata helpers
├── up2stream.py             # Linkplay / UP2STREAM client
├── yamaha.py                # Yamaha RX-V673 client
├── radio.py                 # Radio Browser search and favorites
├── year_lookup.py           # MusicBrainz year lookup
├── templates/ / static/     # UI
├── deploy/                  # systemd unit and nginx sample
├── player_config.json       # Saved speakers
├── radio_favorites.json     # Saved stations
├── catalog.sqlite           # Library index
├── songs_meta.json          # Confidence and verified years
├── curate_music.py          # Terminal curator
├── normalize_volume.py      # Loudness normalizer
├── retag_album.py           # One-album retag for Plex
└── music/                   # Your .mp3 and .flac files
```
