# Deploy on Debian / Ubuntu

Run the year-review UI on an always-on host so you can open it from multiple machines.

**Security:** the app has no login. Prefer a trusted LAN, Tailscale/VPN, or nginx basic auth (sample config below). Do not expose port 8765 to the public internet unprotected.

## 1. Install

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git ffmpeg

sudo useradd --system --home /opt/winnowtunes --shell /usr/sbin/nologin winnow
sudo mkdir -p /opt/winnowtunes
sudo chown winnow:winnow /opt/winnowtunes

# as a user that can write there, or via sudo -u winnow:
git clone https://github.com/jhenline/coda.git /opt/winnowtunes
cd /opt/winnowtunes
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p music
cp .env.example .env
chmod 600 .env
# edit .env: OPENAI_API_KEY=...
sudo chown -R winnow:winnow /opt/winnowtunes
```

## 2. Copy your library (from your Mac)

```bash
rsync -avP ~/coding/music/music/ user@server:/opt/winnowtunes/music/
rsync -avP ~/coding/music/{songs_meta.json,library_index.json,ingested_paths.json,mb_year_cache.json,mb_genre_cache.json} \
  user@server:/opt/winnowtunes/
```

Then on the server: `sudo chown -R winnow:winnow /opt/winnowtunes`.

## Playback diagnostics

House speaker events are appended to `logs/house-playback.jsonl` and mirrored as `[house]` JSON on stderr (`journalctl -u winnowtunes`).

Export play commands, speaker media fetches, and service restarts for a time range:

```bash
chmod +x /opt/winnowtunes/deploy/export-playback-journal.py
/opt/winnowtunes/deploy/export-playback-journal.py \
  --since "2026-12-02 21:00:00" --until "2026-12-03 00:00:00" \
  --year 2026 > /tmp/coda-playback.csv
```

## 3. systemd

Adjust paths/`User` in the unit if you install elsewhere, then:

```bash
sudo cp /opt/winnowtunes/deploy/winnowtunes.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now winnowtunes
sudo systemctl status winnowtunes
```

Smoke-test without systemd (LAN bind):

```bash
cd /opt/winnowtunes
HOST=0.0.0.0 RELOAD=0 .venv/bin/python webapp.py
# open http://<server-ip>:8765
```

Or via uvicorn directly:

```bash
.venv/bin/uvicorn webapp:app --host 0.0.0.0 --port 8765
```

## 4. Optional: nginx + basic auth

```bash
sudo apt install -y nginx apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd-winnow you
sudo cp /opt/winnowtunes/deploy/nginx-winnowtunes.conf /etc/nginx/sites-available/winnowtunes
# edit server_name, then:
sudo ln -sf /etc/nginx/sites-available/winnowtunes /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Keep the systemd unit on `HOST=127.0.0.1` when using nginx.

## 5. Updates

Stop house playback first (and end any YouTube stream to speakers) before restarting the service. Otherwise `systemctl restart` can block for a long time while open media/YouTube HTTP connections shut down.

```bash
cd /opt/winnowtunes
sudo -u winnow git pull
sudo -u winnow .venv/bin/pip install -r requirements.txt
sudo systemctl restart winnowtunes
```

Drop new `.mp3`/`.flac` files into `music/`, then use **Rescan / Ingest** in the UI.
