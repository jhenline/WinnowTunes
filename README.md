# Coda

Coda is a local player for a folder of `.mp3` and `.flac` files. Open it in a browser to browse artists and albums, queue tracks, and play them on this machine or on UP2STREAM speakers. It also plays internet radio, plays a YouTube link, and controls a Yamaha RX-V673. Years, genres, and album tags are edited by hand.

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

Put your audio files in `music/`.

ffmpeg is needed for the command-line curator, the volume normalizer, and YouTube audio that is not already m4a or mp3. yt-dlp downloads that audio.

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

The **Dark** / **Light** button in the header is stored in this browser.

---

## Player

Choose **Output** before you play.

- **Browser** plays on this page.
- While local music is playing in the browser, you can switch **Output** to **House Location(s)** to move the current track (at the same position), the remaining queue, and playback to the checked speakers.
- Switch **Output** back to **Browser** while local music is playing on house speakers to continue here at the same position (speakers stop).
- **UP2STREAM** plays on the checked Linkplay / Arylic speakers. Add each speaker by name and IP; the list is stored in `player_config.json`. Each speaker has its own volume and mute.
- With two or more speakers checked, they play in sync. The host is the speaker at `DEFAULT_SYNC_HOST` in `webapp.py` when that speaker is checked; otherwise it is the saved group host.
- House queue **auto-advance** (next track on speakers without clicking Play in the browser) resets the client’s fetch timer; a brief “waiting for speaker” hint is normal. A red **cannot fetch** banner only appears after a **debounced** failure (not at every track change). If speakers are playing, the status line clears when playback recovers.
- Server diagnostics: append-only `logs/house-playback.jsonl` (play, `media_fetch`, `queue_advance`, UP2STREAM 502) plus `[house]` lines in `journalctl -u winnowtunes`. Export journal play/media/restarts with `deploy/export-playback-journal.py`.

Then open **Radio**, **Local music**, or **YouTube**.

### Local music

Browse by **Artist**, **Album**, or **Tracks**. Search matches artist, title, album, or album artist. Filter by all songs, not verified, verified, or missing a year. On the **Tracks** table, use **Rating** to browse all tracks, loved, liked, liked and loved, unrated, or disliked. Sort the table, and show or hide columns.

Each track has one rating stored in `catalog.sqlite`: **unrated** (default), **dislike**, **like**, or **love**. While a library song is playing, use **Dislike**, **Like**, **Love**, or **Clear** in the now-playing panel. Ratings apply to that file only—not other recordings with the same title. In **Options → Playback**, **Skip disliked tracks** (off by default) leaves disliked songs out of shuffle, play-all, album playback, and the next track, but you can still find them in the library and play them directly. **Ask where to play** (off by default) shows the device vs house speakers prompt before every Play; when off, Coda remembers your **Send to** choice after the first time. Both playback settings are stored in this browser.

- **Play** starts a song. **Queue** adds it.
- **Play all** and **Shuffle all** replace the queue with the songs currently shown and start the first one.
- The local music queue (tracks, order, and which row is current) is stored in `library_queue.json` on the server. Any browser on your network loads that queue on refresh, so you can build a queue on one device and continue on another. Editing the queue on two devices before either refreshes uses last-write-wins; the newer save wins and the other tab picks up the server copy on its next sync or refresh. **Send to**, **Skip disliked tracks**, and **Ask where to play** stay in each browser’s storage, not in the shared queue file.
- The player bar stays available when the library is collapsed: pause, next, stop, seek, and the queue.
- On an album, **Edit album** writes the title, artist, year, and genre you type onto every track in that album.

### Radio

Search [Radio Browser](https://www.radio-browser.info/) by station name and save favorites in `radio_favorites.json`. Starting a station stops the current song. Stopping the station does not resume the queue. HLS stations play in the browser only.

### YouTube

Search YouTube by title or artist, then press **Play** on a result. You can also paste a `youtube.com`, `music.youtube.com`, `youtu.be`, or `youtube-nocookie.com` link and press **Play**. The link has to name one video. A playlist link with no video, and a live or upcoming stream, are refused. Search skips live and upcoming streams in the results list.

The first play waits while yt-dlp downloads the audio, preferring m4a. Other formats are converted to mp3 with ffmpeg. Later plays of the same video use the file in `cache/youtube/`.

There is no time limit on that cache. Coda keeps the 8 videos used most recently and drops the oldest when a 9th is downloaded. Playing a cached video counts as a new use, so it is kept. The video you just started is never the one removed.

The browser plays the downloaded file. Speakers do too, except a video of 3 hours or longer. Those are sent to the speakers as a live 128 kbps MP3 stream, so the speaker does not have to read the index inside a multi-hour file. Seeking one of those restarts the stream at the new position.

Starting a video stops the current song or station and does not resume the queue.

### Receiver

The options menu talks to a Yamaha RX-V673 at `HOST` in `yamaha.py`. It can turn the main zone on or put it in standby, pick an input, and switch between 2 Channel Stereo and 7 Channel Stereo. Choosing an input while the zone is in standby does power it on.

When a house location marked **Attached to Yamaha receiver** is selected, or house playback starts with that location already selected, Coda tries to turn the receiver on, switch to the **4Stream** input, and set **2ch Stereo**. Failures are logged on the server and do not block playback. **Receiver Controls** on that location still handle volume, standby, and 7 Channel Stereo.

---

## Library tools

These live in the options menu.

| Action | What it does |
|--------|----------------|
| **Library stats** | Artist, album, and track counts, year-confidence totals, most-played tracks and artists, and a recent play log (tabbed) |
| **Rescan / Ingest** | Adds files in `music/` that are not in the library yet. Does not change tags |

Fix tags on a **track** with **Edit** in the library table, or on an **album** with **Edit album** when browsing albums. **Edit** writes artist, title, album, album artist, year, genre, and notes. Artist or title changes also rename the file. The song is marked verified. **Look up on MusicBrainz** fills the song form with a year and matching recordings, and **Suggest from MusicBrainz** does the same for an album year and genre. Neither writes until **Save & verify**. A song with no year cannot be verified. Optional **Confidence** and **Source** columns are available from the Columns menu.

Covers are taken from a picture already next to the album, then from a picture embedded in a track, then from the Cover Art Archive. Cached covers live in `art/`. On startup the app can fill missing covers in the background (`CODA_ART_FILL`). **Edit album** can **Find covers** and pick a Cover Art Archive or local picture. That replaces the cached cover and overwrites `folder.jpg` immediately.

### Confidence

| Value | Meaning |
|-------|---------|
| `verified` | You confirmed the year |
| `high` | A past lookup found strong agreement |
| `medium` | A past lookup was uncertain |
| `low` | Tag or filename fallback, or a weak match |
| `missing` | No year found |

These values are records of earlier lookups. Edit and Edit album can ask MusicBrainz for a suggestion, and nothing is written until you save. Rescan only indexes new files.

**Ratings** live in `catalog.sqlite` only (not `songs_meta.json`). Back up `catalog.sqlite` to preserve them. CSV match and similar exports do not include ratings.

Run rating checks:

```bash
.venv/bin/python -m unittest test_ratings
```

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

Retags every track as one compilation album, ordered by original release year, so Plex can play them in sequence. Tagging does not rename files. This tool can still ask MusicBrainz for a year. Pass `--no-musicbrainz` to skip that.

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
├── album_art.py             # Cover lookup and folder.jpg
├── youtube.py               # YouTube download and speaker stream
├── up2stream.py             # Linkplay / UP2STREAM client
├── yamaha.py                # Yamaha RX-V673 client
├── radio.py                 # Radio Browser search and favorites
├── templates/ / static/     # UI
├── deploy/                  # systemd unit and nginx sample
├── player_config.json       # Saved speakers
├── radio_favorites.json     # Saved stations
├── catalog.sqlite           # Library index
├── songs_meta.json          # Confidence and verified years
├── art/                     # Cached album covers
├── cache/youtube/           # Downloaded YouTube audio (kept out of git)
├── curate_music.py          # Terminal curator
├── normalize_volume.py      # Loudness normalizer
├── retag_album.py           # One-album retag for Plex
└── music/                   # Your .mp3 and .flac files
```
