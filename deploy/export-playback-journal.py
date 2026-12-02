#!/usr/bin/env python3
"""Export winnowtunes journal lines for UniFi / playback correlation (CSV on stdout).

Example:
  ./deploy/export-playback-journal.py --since "2026-12-02 21:00:00" --until "2026-12-03 00:00:00" > /tmp/coda-playback.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from datetime import datetime

HTTP_RE = re.compile(
    r"^(\w+ \d+ \d+:\d+:\d+).*?(\d+\.\d+\.\d+\.\d+):\d+ - \"(GET|POST) ([^\"]+) HTTP/[\d.]+\" (\d+)"
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--since",
        default="24 hours ago",
        help='journalctl --since value (default: "24 hours ago")',
    )
    p.add_argument("--until", default=None, help="optional journalctl --until value")
    p.add_argument(
        "--unit",
        default="winnowtunes",
        help="systemd unit name (default: winnowtunes)",
    )
    p.add_argument(
        "--year",
        type=int,
        default=datetime.now().year,
        help="calendar year for journal month/day timestamps",
    )
    return p.parse_args()


def journal_lines(unit: str, since: str, until: str | None) -> list[str]:
    cmd = ["journalctl", "-u", unit, "--since", since, "--no-pager"]
    if until:
        cmd.extend(["--until", until])
    return subprocess.check_output(cmd, text=True, errors="replace").splitlines()


def main() -> int:
    args = parse_args()
    rows: list[dict[str, str]] = []
    try:
        lines = journal_lines(args.unit, args.since, args.until)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for line in lines:
        if "Stopped " + args.unit in line or "Started " + args.unit in line:
            ts = line[:15].strip()
            try:
                utc = datetime.strptime(f"{args.year} {ts}", "%Y %b %d %H:%M:%S")
            except ValueError:
                continue
            kind = "service_stop" if "Stopped" in line else "service_start"
            rows.append(
                {
                    "utc_time": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "kind": kind,
                    "client_ip": "",
                    "path_or_detail": args.unit,
                    "http_status": "",
                }
            )
            continue

        m = HTTP_RE.search(line)
        if not m:
            continue
        ts_s, ip, method, path, status = m.groups()
        try:
            utc = datetime.strptime(f"{args.year} {ts_s}", "%Y %b %d %H:%M:%S")
        except ValueError:
            continue

        if path == "/api/player/play" and method == "POST":
            kind = "play"
        elif path.startswith("/api/media/") and method == "GET":
            kind = "media_fetch"
        elif path.startswith("/api/player/") and status == "502":
            kind = "player_502"
        else:
            continue

        rows.append(
            {
                "utc_time": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "kind": kind,
                "client_ip": ip,
                "path_or_detail": path,
                "http_status": status,
            }
        )

    w = csv.DictWriter(
        sys.stdout,
        fieldnames=["utc_time", "kind", "client_ip", "path_or_detail", "http_status"],
    )
    w.writeheader()
    w.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())