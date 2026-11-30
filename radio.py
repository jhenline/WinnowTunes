"""Radio Browser search and saved stations."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from music_lib import ROOT

FAVORITES_FILE = os.path.join(ROOT, "radio_favorites.json")
RADIO_BROWSER = "https://de1.api.radio-browser.info"
USER_AGENT = "Coda/1.0"

SEEDED = [
    {
        "id": "eagle969",
        "name": "96.9 The Eagle",
        "stream_url": "https://live.amperwave.net/direct/audacy-ksegfmaac-imc",
        "homepage": "https://www.audacy.com/stations/eagle969",
        "stationuuid": None,
        "codec": "AAC",
        "country": "United States",
        "hls": False,
    },
    {
        "id": "eagle1069",
        "name": "106.9 The Eagle",
        "stream_url": "https://live.amperwave.net/direct/alphacorporate-kdglfmaac-imc4",
        "homepage": "https://www.theeagle1069.com/",
        "stationuuid": None,
        "codec": "AAC",
        "country": "United States",
        "hls": False,
    },
]


class RadioError(Exception):
    """Directory unreachable or station rejected."""


def _get_json(url: str, timeout: float = 8.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        raise RadioError(f"Radio directory HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise RadioError(f"Radio directory unreachable: {e.reason}") from e
    except TimeoutError as e:
        raise RadioError("Radio directory timed out") from e
    except json.JSONDecodeError as e:
        raise RadioError("Radio directory returned invalid data") from e


def stream_url(value: str) -> str:
    raw = (value or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid stream URL")
    return raw


def is_hls(url: str, flagged: bool = False) -> bool:
    if flagged:
        return True
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".m3u8")


def search(query: str, limit: int = 20) -> list[dict]:
    q = (query or "").strip()
    if not q:
        raise ValueError("Enter a station name")
    params = urllib.parse.urlencode(
        {
            "name": q[:80],
            "hidebroken": "true",
            "limit": str(max(1, min(limit, 30))),
            "order": "clickcount",
            "reverse": "true",
        }
    )
    data = _get_json(f"{RADIO_BROWSER}/json/stations/search?{params}")
    if not isinstance(data, list):
        raise RadioError("Radio directory returned invalid data")
    stations = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = (item.get("url_resolved") or item.get("url") or "").strip()
        if not url:
            continue
        try:
            url = stream_url(url)
        except ValueError:
            continue
        hls = is_hls(url, bool(item.get("hls")))
        stations.append(
            {
                "stationuuid": item.get("stationuuid") or None,
                "name": item.get("name") or "Station",
                "stream_url": url,
                "homepage": item.get("homepage") or "",
                "country": item.get("country") or "",
                "tags": item.get("tags") or "",
                "codec": item.get("codec") or "",
                "hls": hls,
            }
        )
    return stations


def register_click(stationuuid: str | None) -> None:
    """Tell Radio Browser a station was played. Failure does not block playback."""
    if not stationuuid:
        return
    safe = urllib.parse.quote(stationuuid, safe="")
    try:
        _get_json(f"{RADIO_BROWSER}/json/url/{safe}", timeout=6.0)
    except RadioError:
        return


def _read_favorites() -> list[dict]:
    try:
        with open(FAVORITES_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("stream_url")]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _write_favorites(items: list[dict]) -> None:
    tmp = FAVORITES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)
        f.write("\n")
    os.replace(tmp, FAVORITES_FILE)


def favorites() -> list[dict]:
    if not os.path.exists(FAVORITES_FILE):
        _write_favorites([dict(item) for item in SEEDED])
        return [dict(item) for item in SEEDED]
    return _read_favorites()


def add_favorite(station: dict) -> dict:
    url = stream_url(station["stream_url"])
    items = favorites()
    uuid = station.get("stationuuid") or None
    for item in items:
        if uuid and item.get("stationuuid") == uuid:
            return item
        if item.get("stream_url") == url:
            return item
    saved = {
        "id": os.urandom(4).hex(),
        "name": (station.get("name") or "Station").strip()[:120],
        "stream_url": url,
        "homepage": (station.get("homepage") or "").strip(),
        "stationuuid": uuid,
        "codec": station.get("codec") or "",
        "country": station.get("country") or "",
        "hls": is_hls(url, bool(station.get("hls"))),
    }
    items.append(saved)
    _write_favorites(items)
    return saved


def remove_favorite(favorite_id: str) -> None:
    items = favorites()
    kept = [item for item in items if item.get("id") != favorite_id]
    if len(kept) == len(items):
        raise ValueError("Favorite not found")
    _write_favorites(kept)
