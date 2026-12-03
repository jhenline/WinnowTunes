#!/usr/bin/env python3
"""
Coda — local music library UI.

  .venv/bin/python webapp.py
  # or: .venv/bin/uvicorn webapp:app --reload --port 8765
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
from datetime import datetime, timezone
import secrets
import sys
import threading
import time
import urllib.parse
from typing import Any, Callable, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from album_art import (
    apply_art_candidate,
    ensure_album_art,
    fill_album_art,
    list_art_candidates,
    local_art_preview,
)
from combined_lookup import run_combined_lookup
from csv_match import find_best_match
from genre_lookup import GenreLookup, fill_genre_for_path, is_suspicious_genre, suggest_album
from catalog import (
    album_for_track_path,
    catalog_table_page,
    library_counts,
    list_albums,
    list_catalog_tables,
    list_artists,
    load_track_about,
    add_to_buy,
    list_to_buy,
    query_track_tags,
    record_play,
    remove_to_buy,
    mark_paths_verified,
    normalize_rating,
    save_track_about,
    set_track_rating,
    set_track_verified,
    song_excluded_for_playback,
    song_matches_rating_filter,
    sync_catalog,
    recent_plays,
    top_artists,
    top_tracks,
    track_count,
)
from music_lib import (
    CONFIDENCE_ORDER,
    ROOT,
    apply_album_track_metadata,
    apply_metadata_fix,
    apply_year_fix,
    build_song_summary,
    collection_name,
    cache_key,
    find_duplicate_paths,
    get_library_summaries,
    get_songs,
    is_nested_track,
    list_new_song_paths,
    load_cache,
    load_meta,
    mark_paths_ingested,
    resolve_path_by_id,
    save_meta,
    seed_meta_for_songs,
    shelf_label,
    song_summary,
    utc_now_iso,
)
from openai_lookup import about_track, openai_configured
from up2stream import EQ_GAP_SECS, Up2StreamError, get_eq, join_group, normalize_host, playback_snapshot, set_eq, slave_list
from up2stream import pause as up2_pause
from up2stream import play as up2_play
from up2stream import resume as up2_resume
from up2stream import seek as up2_seek
from up2stream import set_mute as up2_set_mute
from up2stream import set_slave_mute as up2_set_slave_mute
from up2stream import set_slave_volume as up2_set_slave_volume
from up2stream import set_volume as up2_set_volume
from up2stream import stop as up2_stop
from up2stream import ungroup as up2_ungroup
from radio import RadioError
from radio import add_favorite as radio_add_favorite
from radio import favorites as radio_favorites
from radio import fetch_now_playing as radio_fetch_now_playing
from radio import is_hls as radio_is_hls
from radio import now_playing_art as radio_now_playing_art
from radio import register_click as radio_register_click
from radio import remove_favorite as radio_remove_favorite
from radio import resolve_now_playing_url as radio_resolve_now_playing
from radio import search as radio_search
from radio import stream_url as radio_stream_url
from yamaha import YamahaError
from yamaha import set_input as yamaha_set_input
from yamaha import set_power as yamaha_set_power
from yamaha import set_program as yamaha_set_program
from yamaha import set_volume as yamaha_set_volume
from yamaha import prepare_for_house_streaming as yamaha_prepare_for_house_streaming
from yamaha import status as yamaha_status
from year_lookup import MusicBrainzClient, lookup_year
from youtube import YouTubeError
from youtube import begin_speaker_stream as youtube_begin_stream
from youtube import cached as youtube_cached
from youtube import end_speaker_stream as youtube_end_stream
from youtube import media_path as youtube_media_path
from youtube import prepare as youtube_prepare
from youtube import prepare_id as youtube_prepare_id
from youtube import search as youtube_search
from youtube import read_speaker_chunk as youtube_read_chunk
from youtube import stop_speaker_stream as youtube_stop_stream

load_dotenv(os.path.join(ROOT, ".env"))

STATIC_DIR = os.path.join(ROOT, "static")
TEMPLATES_DIR = os.path.join(ROOT, "templates")
ASSETS_DIR = os.path.join(ROOT, "assets")
PLAYER_CONFIG_FILE = os.path.join(ROOT, "player_config.json")
LIBRARY_QUEUE_FILE = os.path.join(ROOT, "library_queue.json")
HOUSE_LOG_DIR = os.path.join(ROOT, "logs")
HOUSE_LOG_FILE = os.path.join(HOUSE_LOG_DIR, "house-playback.jsonl")
_house_log_lock = threading.Lock()
_library_queue_lock = threading.Lock()
_player_state: dict[str, Any] = {
    "song_id": None,
    "media_url": None,
    "fetched_ids": set(),
    "queue_ids": [],
    "queue_items": [],
    "media_base_url": None,
    "ignore_stop_until": 0.0,
}
_player_lock = threading.Lock()
HOUSE_STOP_GRACE_SECS = 4.0
_match_songs_cache: tuple[float, list[dict]] = (0.0, [])

app = FastAPI(title="Coda", docs_url="/api/docs")
templates = Jinja2Templates(directory=TEMPLATES_DIR)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if os.path.isdir(ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")

_mb = MusicBrainzClient()


def _kick_art_fill() -> None:
    flag = (os.environ.get("CODA_ART_FILL") or "1").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return

    def run() -> None:
        try:
            sync_catalog()
            result = fill_album_art(mb=_mb)
            print(
                f"  [art] found {result['found']}, missing {result['missing']}, failed {result['failed']}",
                file=sys.stderr,
            )
        except Exception as exc:
            print(f"  [art] fill failed: {exc}", file=sys.stderr)

    threading.Thread(target=run, name="coda-album-art", daemon=True).start()


_kick_art_fill()


class SongPatch(BaseModel):
    year: int | None = Field(default=None, ge=1900, le=2100)
    artist: str | None = None
    title: str | None = None
    album: str | None = None
    album_artist: str | None = None
    genre: str | None = None
    verified: bool | None = None
    notes: str | None = None
    apply_suggested: bool | None = None


class SongRatingBody(BaseModel):
    rating: Literal["dislike", "like", "love"] | None


class AlbumMetadataBody(BaseModel):
    album: str | None = None
    album_artist: str | None = None
    year: int | None = Field(default=None, ge=1900, le=2100)
    genre: str | None = None


class AlbumSuggestBody(BaseModel):
    album: str | None = None
    album_artist: str | None = None


class AlbumArtPickBody(BaseModel):
    source: Literal["cache", "sidecar", "embedded", "caa"]
    release_id: str | None = None
    image_id: str | int | None = None


class SongSuggestBody(BaseModel):
    artist: str = ""
    title: str = ""


class LookupBody(BaseModel):
    force: bool = False


class BatchApplyBody(BaseModel):
    dry_run: bool = True
    min_confidence: Literal["high", "medium"] = "high"


class PlayerDeviceBody(BaseModel):
    name: str
    host: str
    note: str = Field(default="", max_length=80)
    yamaha: bool = False


class PlayerSelectionBody(BaseModel):
    ids: list[str]


class PlayerDeviceOrderBody(BaseModel):
    ids: list[str]


class PlayerGroupHostBody(BaseModel):
    id: str


class PlayerStopBody(BaseModel):
    ungroup: bool = False


class PlayerQueueItem(BaseModel):
    id: str
    artist: str = ""
    title: str = ""
    album: str = ""
    year: int | None = None
    album_id: int | None = None
    cover: str | None = None
    duration_secs: float | None = None
    rating: str | None = None


class PlayerPlayBody(BaseModel):
    song_id: str
    media_base_url: str
    queue: list[str | PlayerQueueItem] | None = None


class PlayerQueueBody(BaseModel):
    song_ids: list[str] = Field(default_factory=list)
    items: list[PlayerQueueItem] | None = None


class LibraryQueuePutBody(BaseModel):
    items: list[PlayerQueueItem] = Field(default_factory=list)
    index: int = -1
    revision: int = Field(ge=0)


class PlayerSeekBody(BaseModel):
    seconds: float = Field(ge=0)


class PlayerVolumeBody(BaseModel):
    device_id: str
    volume: int = Field(ge=0, le=100)


class PlayerMuteBody(BaseModel):
    device_id: str
    mute: bool


class PlayerToneBody(BaseModel):
    device_id: str
    bass: int | None = Field(default=None, ge=0, le=10)
    treble: int | None = Field(default=None, ge=0, le=10)


class YamahaInputBody(BaseModel):
    input: str = Field(min_length=1, max_length=32)


class YamahaPowerBody(BaseModel):
    on: bool


class YamahaProgramBody(BaseModel):
    program: str = Field(min_length=1, max_length=32)


class YamahaVolumeBody(BaseModel):
    volume: int = Field(ge=0, le=100)


class RadioFavoriteBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    stream_url: str = Field(min_length=8, max_length=500)
    homepage: str = ""
    stationuuid: str | None = None
    codec: str = ""
    country: str = ""
    hls: bool = False


class PlayBody(BaseModel):
    song_id: str = Field(min_length=1, max_length=64)


class RadioPlayBody(BaseModel):
    name: str = ""
    stream_url: str = Field(min_length=8, max_length=500)
    stationuuid: str | None = None
    output: Literal["browser", "up2stream"] = "browser"
    hls: bool = False


class RadioLibraryCheckBody(BaseModel):
    artist: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    station: str = Field(default="", max_length=120)
    add: bool = False


class YouTubePlayBody(BaseModel):
    url: str = Field(default="", max_length=500)
    video_id: str = Field(default="", max_length=11)
    output: Literal["browser", "up2stream"] = "browser"
    media_base_url: str = ""


class YouTubeSeekBody(BaseModel):
    video_id: str = Field(min_length=11, max_length=11)
    seconds: float = Field(ge=0, le=172800)
    media_base_url: str = ""


def _public_song(s: dict) -> dict:
    """Drop absolute path from API responses."""
    out = {k: v for k, v in s.items() if k != "path"}
    return out


def _parse_id_list(value: str | None) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    if not value:
        return ids
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            n = int(part)
        except ValueError:
            continue
        if n in seen:
            continue
        seen.add(n)
        ids.append(n)
    return ids


def _list_songs() -> list[dict]:
    return get_library_summaries()


def _load_player_config() -> dict:
    try:
        with open(PLAYER_CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_player_config(cfg: dict) -> None:
    tmp = PLAYER_CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.replace(tmp, PLAYER_CONFIG_FILE)


def _migrate_player_config(raw: dict) -> dict:
    devices: list[dict] = []
    seen_ids: set[str] = set()
    incoming = raw.get("devices") if isinstance(raw.get("devices"), list) else []
    for item in incoming:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        try:
            host = normalize_host(str(item.get("host") or ""))
        except ValueError:
            continue
        did = str(item.get("id") or "").strip() or secrets.token_hex(4)
        while did in seen_ids:
            did = secrets.token_hex(4)
        seen_ids.add(did)
        note = str(item.get("note") or "").strip()[:80]
        yamaha = bool(item.get("yamaha"))
        devices.append(
            {"id": did, "name": name or host, "host": host, "note": note, "yamaha": yamaha}
        )
    if not devices:
        fallback = (raw.get("host") or os.environ.get("UP2STREAM_HOST") or "").strip()
        if fallback:
            try:
                host = normalize_host(fallback)
                devices.append(
                    {
                        "id": secrets.token_hex(4),
                        "name": "UP2STREAM",
                        "host": host,
                        "note": "",
                        "yamaha": False,
                    }
                )
            except ValueError:
                pass
    ids = {d["id"] for d in devices}
    selected = raw.get("selected_ids") if isinstance(raw.get("selected_ids"), list) else []
    selected_ids = [str(s) for s in selected if str(s) in ids]
    if not selected_ids and devices:
        selected_ids = [devices[0]["id"]]
    group_host_id = str(raw.get("group_host_id") or "")
    if group_host_id not in ids:
        group_host_id = selected_ids[0] if selected_ids else ""
    yamaha_seen = False
    for device in devices:
        if device.get("yamaha"):
            if yamaha_seen:
                device["yamaha"] = False
            yamaha_seen = True
        else:
            device["yamaha"] = False
    return {
        "devices": devices,
        "selected_ids": selected_ids,
        "group_host_id": group_host_id,
    }


def _assign_yamaha(devices: list[dict], device_id: str, on: bool) -> None:
    for device in devices:
        if on:
            device["yamaha"] = device["id"] == device_id
        elif device["id"] == device_id:
            device["yamaha"] = False


def _player_config() -> dict:
    raw = _load_player_config()
    migrated = _migrate_player_config(raw)
    stale = (
        "host" in raw
        or not isinstance(raw.get("devices"), list)
        or "group_host_id" not in raw
    )
    if stale:
        _save_player_config(migrated)
    return migrated


def _persist_player_config(cfg: dict) -> dict:
    migrated = _migrate_player_config(cfg)
    _save_player_config(migrated)
    return migrated


def _default_library_queue() -> dict[str, Any]:
    return {"items": [], "index": -1, "revision": 0, "updated_at": 0.0}


def _normalize_library_queue_item(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, PlayerQueueItem):
        raw = raw.model_dump()
    if not isinstance(raw, dict):
        return None
    sid = str(raw.get("id") or "").strip()
    if not sid:
        return None
    item: dict[str, Any] = {
        "id": sid,
        "artist": str(raw.get("artist") or ""),
        "title": str(raw.get("title") or ""),
        "album": str(raw.get("album") or ""),
        "year": raw.get("year"),
        "album_id": raw.get("album_id"),
        "cover": raw.get("cover"),
        "duration_secs": raw.get("duration_secs"),
    }
    rating = raw.get("rating")
    if rating in ("dislike", "like", "love"):
        item["rating"] = rating
    return item


def _migrate_library_queue(raw: dict) -> dict[str, Any]:
    base = _default_library_queue()
    if not isinstance(raw, dict):
        return base
    items_in = raw.get("items") if isinstance(raw.get("items"), list) else []
    items: list[dict[str, Any]] = []
    for entry in items_in:
        norm = _normalize_library_queue_item(entry)
        if norm:
            items.append(norm)
    index = int(raw.get("index") if raw.get("index") is not None else -1)
    if index >= len(items):
        index = len(items) - 1 if items else -1
    if items and index < -1:
        index = -1
    revision = int(raw.get("revision") or 0)
    if revision < 0:
        revision = 0
    updated_at = float(raw.get("updated_at") or 0.0)
    return {
        "items": items,
        "index": index,
        "revision": revision,
        "updated_at": updated_at,
    }


def _load_library_queue_file() -> dict[str, Any]:
    try:
        with open(LIBRARY_QUEUE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return _migrate_library_queue(data)
    except (OSError, json.JSONDecodeError):
        pass
    return _default_library_queue()


def _save_library_queue(state: dict[str, Any]) -> None:
    migrated = _migrate_library_queue(state)
    tmp = LIBRARY_QUEUE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(migrated, f, indent=2)
        f.write("\n")
    os.replace(tmp, LIBRARY_QUEUE_FILE)


def _library_queue_snapshot() -> dict[str, Any]:
    with _library_queue_lock:
        return _load_library_queue_file()


def _persist_library_queue_index_for_song(song_id: str | None) -> None:
    if not song_id:
        return
    with _library_queue_lock:
        state = _load_library_queue_file()
        items = state["items"]
        idx = next((i for i, it in enumerate(items) if it.get("id") == song_id), None)
        if idx is None:
            return
        if state["index"] == idx:
            return
        state["index"] = idx
        state["revision"] = int(state["revision"]) + 1
        state["updated_at"] = time.time()
        _save_library_queue(state)


def _player_host() -> str | None:
    selected = _selected_devices()
    if not selected:
        return None
    if len(selected) >= 2:
        return _group_host_device(selected)["host"]
    return selected[0]["host"]


def _selected_devices() -> list[dict]:
    cfg = _player_config()
    by_id = {d["id"]: d for d in cfg["devices"]}
    return [by_id[i] for i in cfg["selected_ids"] if i in by_id]


def _require_selected_devices() -> list[dict]:
    devices = _selected_devices()
    if not devices:
        raise HTTPException(400, "Select at least one UP2STREAM device")
    return devices


def _selection_includes_yamaha(cfg: dict) -> bool:
    selected = set(cfg.get("selected_ids") or [])
    for device in cfg.get("devices") or []:
        if device.get("id") in selected and device.get("yamaha"):
            return True
    return False


_yamaha_prepared_at = 0.0
YAMAHA_PREPARE_COOLDOWN_SECS = 20.0


def _prepare_yamaha_if_needed() -> None:
    if not _selection_includes_yamaha(_player_config()):
        return
    global _yamaha_prepared_at
    if time.monotonic() - _yamaha_prepared_at < YAMAHA_PREPARE_COOLDOWN_SECS:
        return
    try:
        yamaha_prepare_for_house_streaming()
        _yamaha_prepared_at = time.monotonic()
    except Exception as exc:
        print(f"  [yamaha] prepare failed: {exc}", file=sys.stderr)


def _device_by_id(device_id: str) -> dict:
    for device in _player_config()["devices"]:
        if device["id"] == device_id:
            return device
    raise HTTPException(404, "Device not found")


DEFAULT_SYNC_HOST = "192.168.1.91"


def _pinned_sync_host(selected: list[dict]) -> dict | None:
    if len(selected) < 2:
        return None
    return next((d for d in selected if d.get("host") == DEFAULT_SYNC_HOST), None)


def _group_host_device(selected: list[dict] | None = None) -> dict | None:
    selected = _selected_devices() if selected is None else selected
    if not selected:
        return None
    pinned = _pinned_sync_host(selected)
    if pinned:
        return pinned
    cfg = _player_config()
    host_id = cfg.get("group_host_id")
    return next((d for d in selected if d["id"] == host_id), selected[0])


def _release_group() -> None:
    host_id = _player_state.get("grouped_host_id") or _player_config().get("group_host_id")
    if not host_id:
        return
    try:
        device = _device_by_id(host_id)
    except HTTPException:
        _player_state["grouped_host_id"] = None
        return
    try:
        up2_ungroup(device["host"])
    except Up2StreamError:
        pass
    _player_state["grouped_host_id"] = None


def _slave_ips(master_host: str) -> set[str]:
    slaves = slave_list(master_host)
    ips = set()
    for slave in slaves:
        if isinstance(slave, dict):
            ip = _host_ip(str(slave.get("ip") or ""))
            if ip:
                ips.add(ip)
    return ips


def _ensure_group() -> tuple[dict, list[dict]]:
    selected = _require_selected_devices()
    if len(selected) < 2:
        _release_group()
        return selected[0], []
    host = _group_host_device(selected)
    guests = [d for d in selected if d["id"] != host["id"]]
    previous = _player_state.get("grouped_host_id")
    if previous and previous != host["id"]:
        try:
            up2_ungroup(_device_by_id(previous)["host"])
        except (HTTPException, Up2StreamError):
            pass
    missing = guests
    for _attempt in (1, 2):
        try:
            joined = _slave_ips(host["host"])
        except Up2StreamError:
            joined = set()
        missing = [g for g in guests if _host_ip(g["host"]) not in joined]
        if not missing:
            break
        errors: list[str] = []
        for guest in missing:
            try:
                join_group(guest["host"], host["host"])
            except Up2StreamError as e:
                errors.append(f"{guest['name']}: {e}")
        if errors and _attempt == 2 and len(errors) == len(missing):
            raise HTTPException(502, "; ".join(errors))
        time.sleep(1.2)
    if missing:
        names = ", ".join(g["name"] for g in missing)
        raise HTTPException(
            502,
            f"{names} did not join {host['name']}. "
            "Allow those speakers to reach each other.",
        )
    _player_state["grouped_host_id"] = host["id"]
    return host, guests


def _transport_target() -> dict:
    selected = _require_selected_devices()
    if len(selected) >= 2:
        return _group_host_device(selected)
    return selected[0]


def _group_status() -> dict:
    selected = _selected_devices()
    host = _group_host_device(selected) if selected else None
    info = {
        "group_host_id": host["id"] if host else None,
        "group_host_name": host["name"] if host else None,
        "grouped": len(selected) >= 2,
        "group_ready": False,
        "group_missing": [],
    }
    if len(selected) < 2 or not host:
        return info
    try:
        joined = _slave_ips(host["host"])
    except Up2StreamError as e:
        info["group_error"] = str(e)
        info["group_missing"] = [d["name"] for d in selected if d["id"] != host["id"]]
        return info
    missing = [d["name"] for d in selected if d["id"] != host["id"] and _host_ip(d["host"]) not in joined]
    info["group_missing"] = missing
    info["group_ready"] = not missing
    return info


def _run_on_selected(fn: Callable[[dict], Any]) -> dict:
    devices = _require_selected_devices()
    ok: list[str] = []
    errors: list[dict] = []
    for device in devices:
        try:
            fn(device)
            ok.append(device["id"])
        except Up2StreamError as e:
            errors.append({"id": device["id"], "name": device["name"], "error": str(e)})
    if not ok:
        raise HTTPException(502, errors[0]["error"] if errors else "No devices responded")
    return {"ok": True, "device_ids": ok, "errors": errors}


def _media_origin(base: str) -> str:
    parsed = urllib.parse.urlparse((base or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            400, "media_base_url must be an origin like http://192.168.1.128:8765"
        )
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise HTTPException(
            400, "media_base_url must be an origin like http://192.168.1.128:8765"
        )
    return f"{parsed.scheme}://{parsed.netloc}"


def _abs_media_url(base: str, song_id: str) -> str:
    origin = _media_origin(base)
    path = resolve_path_by_id(song_id)
    ext = os.path.splitext(path)[1].lstrip(".").lower() if path else "mp3"
    if ext not in ("mp3", "flac"):
        ext = "mp3"
    return f"{origin}/api/media/{song_id}.{ext}"


def _player_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, Up2StreamError):
        return HTTPException(502, str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(400, str(exc))
    return HTTPException(502, str(exc))


def _host_ip(host: str | None) -> str | None:
    if not host:
        return None
    return host.split(":")[0]


def _request_ip(request: Request) -> str | None:
    if request.client and request.client.host:
        return request.client.host
    return None


def _log_house_event(event: str, **fields: Any) -> None:
    payload = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "event": event,
        **{k: v for k, v in fields.items() if v is not None},
    }
    line = json.dumps(payload, ensure_ascii=False)
    try:
        with _house_log_lock:
            os.makedirs(HOUSE_LOG_DIR, exist_ok=True)
            with open(HOUSE_LOG_FILE, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except OSError as exc:
        print(f"  [house] log write failed: {exc}", file=sys.stderr)
    print(f"  [house] {line}", file=sys.stderr)


def _fetched_ids() -> set[str]:
    ids = _player_state.get("fetched_ids")
    if not isinstance(ids, set):
        ids = set()
        _player_state["fetched_ids"] = ids
    return ids


def _note_media_fetch(request: Request, song_id: str | None = None) -> None:
    client = _request_ip(request)
    if not client:
        return
    fetched = _fetched_ids()
    for device in _player_config()["devices"]:
        if _host_ip(device["host"]) == client:
            fetched.add(device["id"])
            _log_house_event(
                "media_fetch",
                client_ip=client,
                device_id=device["id"],
                device_name=device.get("name"),
                song_id=song_id or None,
            )


def _player_flags() -> dict[str, Any]:
    selected = _selected_devices()
    selected_ids = {d["id"] for d in selected}
    fetched = _fetched_ids()
    host = _group_host_device(selected) if len(selected) >= 2 else None
    if host:
        media_fetched = host["id"] in fetched
    else:
        media_fetched = bool(selected_ids and fetched.intersection(selected_ids))
    with _player_lock:
        song_id = _player_state.get("song_id")
        queue_ids = list(_player_state.get("queue_ids") or [])
        queue_items = [dict(item) for item in (_player_state.get("queue_items") or [])]
    return {
        "song_id": song_id,
        "queue": queue_ids,
        "queue_items": queue_items,
        "media_fetched": media_fetched,
        "selected_ids": [d["id"] for d in selected],
        **_group_status(),
    }


def _normalize_song_ids(ids: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in ids or []:
        if raw is None:
            continue
        sid = str(raw).strip()
        if sid:
            out.append(sid)
    return out


def _blank_queue_item(song_id: str) -> dict[str, Any]:
    return {
        "id": song_id,
        "artist": "",
        "title": "",
        "album": "",
        "year": None,
        "album_id": None,
        "cover": None,
        "duration_secs": None,
    }


def _queue_item_from_any(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, PlayerQueueItem):
        raw = raw.model_dump()
    if isinstance(raw, str):
        sid = raw.strip()
        return _blank_queue_item(sid) if sid else None
    if not isinstance(raw, dict):
        return None
    sid = str(raw.get("id") or "").strip()
    if not sid:
        return None
    year = raw.get("year")
    if year is not None and not isinstance(year, int):
        try:
            year = int(year)
        except (TypeError, ValueError):
            year = None
    cover = raw.get("cover")
    if cover is not None:
        cover = str(cover)
    duration = raw.get("duration_secs")
    return {
        "id": sid,
        "artist": str(raw.get("artist") or ""),
        "title": str(raw.get("title") or ""),
        "album": str(raw.get("album") or ""),
        "year": year,
        "album_id": raw.get("album_id"),
        "cover": cover,
        "duration_secs": duration if isinstance(duration, (int, float)) else None,
    }


def _parse_queue_entries(raw: list | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in raw or []:
        item = _queue_item_from_any(entry)
        if item:
            items.append(item)
    return items


def _hydrate_queue_item(item: dict[str, Any]) -> dict[str, Any]:
    if item.get("title") or item.get("artist"):
        return item
    path = resolve_path_by_id(item["id"])
    if not path or not os.path.isfile(path):
        return item
    try:
        summary = _public_song(song_summary(path))
    except Exception:
        return item
    return {
        "id": item["id"],
        "artist": summary.get("artist") or "",
        "title": summary.get("title") or "",
        "album": summary.get("album") or "",
        "year": summary.get("year"),
        "album_id": summary.get("album_id"),
        "cover": summary.get("cover"),
        "duration_secs": summary.get("duration_secs"),
    }


def _hydrate_queue_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_hydrate_queue_item(item) for item in items]


def _remaining_queue(song_id: str | None, ids: list[str]) -> list[str]:
    if song_id and song_id in ids:
        return ids[ids.index(song_id) :]
    if song_id:
        return [song_id, *ids]
    return ids


def _remaining_queue_items(song_id: str | None, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [item["id"] for item in items]
    if song_id and song_id in ids:
        return items[ids.index(song_id) :]
    if song_id:
        return [_hydrate_queue_item(_blank_queue_item(song_id)), *items]
    return items


def _clear_house_library() -> None:
    with _player_lock:
        _player_state["song_id"] = None
        _player_state["media_url"] = None
        _player_state["fetched_ids"] = set()
        _player_state["queue_ids"] = []
        _player_state["queue_items"] = []
        _player_state["media_base_url"] = None
        _player_state["ignore_stop_until"] = 0.0


def _remember_house_play(
    song_id: str, media_url: str, media_base_url: str, queue: list | None
) -> tuple[list[str], list[dict[str, Any]]]:
    origin = _media_origin(media_base_url)
    items = _hydrate_queue_items(_remaining_queue_items(song_id, _parse_queue_entries(queue)))
    ids = [item["id"] for item in items]
    with _player_lock:
        _player_state["song_id"] = song_id
        _player_state["media_url"] = media_url
        _player_state["fetched_ids"] = set()
        _player_state["queue_ids"] = ids
        _player_state["queue_items"] = items
        _player_state["media_base_url"] = origin
        _player_state["ignore_stop_until"] = time.monotonic() + HOUSE_STOP_GRACE_SECS
    _persist_library_queue_index_for_song(song_id)
    return ids, items


def _house_queue_tick() -> None:
    with _player_lock:
        song_id = _player_state.get("song_id")
        queue_ids = list(_player_state.get("queue_ids") or [])
        queue_items = [dict(item) for item in (_player_state.get("queue_items") or [])]
        media_base = _player_state.get("media_base_url")
        ignore_until = float(_player_state.get("ignore_stop_until") or 0)
    if not song_id or not media_base:
        return
    if time.monotonic() < ignore_until:
        return
    selected = _selected_devices()
    if not selected:
        return
    target = _group_host_device(selected) if len(selected) >= 2 else selected[0]
    try:
        snap = playback_snapshot(target["host"])
    except Up2StreamError:
        return
    status = str(snap.get("status") or "stop").lower()
    if status != "stop":
        return
    if not _player_flags().get("media_fetched"):
        return
    if song_id in queue_ids:
        cut = queue_ids.index(song_id) + 1
        rest = queue_ids[cut:]
        rest_items = queue_items[cut:] if len(queue_items) >= cut else []
    else:
        rest = queue_ids
        rest_items = queue_items
    next_id = None
    while rest:
        candidate = rest[0]
        path = resolve_path_by_id(candidate)
        if path and os.path.isfile(path):
            next_id = candidate
            break
        rest = rest[1:]
        if rest_items:
            rest_items = rest_items[1:]
    if not next_id:
        with _player_lock:
            if _player_state.get("song_id") == song_id:
                _player_state["song_id"] = None
                _player_state["media_url"] = None
                _player_state["fetched_ids"] = set()
                _player_state["queue_ids"] = []
                _player_state["queue_items"] = []
                _player_state["media_base_url"] = None
                _player_state["ignore_stop_until"] = 0.0
        return
    if len(rest_items) != len(rest) or any(
        not item or item.get("id") != sid for item, sid in zip(rest_items, rest)
    ):
        rest_items = [_blank_queue_item(sid) for sid in rest]
    try:
        media_url = _abs_media_url(media_base, next_id)
        _play_url_on_selected(media_url)
    except HTTPException:
        return
    with _player_lock:
        if _player_state.get("song_id") != song_id:
            return
        _player_state["song_id"] = next_id
        _player_state["media_url"] = media_url
        _player_state["fetched_ids"] = set()
        _player_state["queue_ids"] = rest
        _player_state["queue_items"] = rest_items
        _player_state["media_base_url"] = media_base
        _player_state["ignore_stop_until"] = time.monotonic() + HOUSE_STOP_GRACE_SECS
    _persist_library_queue_index_for_song(next_id)
    _log_house_event(
        "queue_advance",
        from_song_id=song_id,
        song_id=next_id,
        queue_len=len(rest),
    )


def _house_queue_loop() -> None:
    while True:
        time.sleep(1.0)
        try:
            _house_queue_tick()
        except Exception as exc:
            print(f"  [queue] advance failed: {exc}", file=sys.stderr)


def _kick_house_queue() -> None:
    threading.Thread(target=_house_queue_loop, name="coda-house-queue", daemon=True).start()


def _live_device(device: dict, selected_ids: set[str], *, include_eq: bool = False) -> dict:
    out = {
        "id": device["id"],
        "name": device["name"],
        "host": device["host"],
        "selected": device["id"] in selected_ids,
        "media_fetched": device["id"] in _fetched_ids(),
    }
    try:
        snap = playback_snapshot(device["host"], timeout=2.5)
        out.update(snap)
        if include_eq:
            try:
                out.update(get_eq(device["host"], timeout=2.5))
            except Up2StreamError:
                pass
    except Up2StreamError as e:
        out["reachable"] = False
        out["error"] = str(e)
    out["note"] = str(device.get("note") or "").strip()
    out["yamaha"] = bool(device.get("yamaha"))
    return out


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"title": "Coda"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    path = os.path.join(ASSETS_DIR, "favicon.png")
    if not os.path.isfile(path):
        raise HTTPException(404, "No favicon")
    return FileResponse(path, media_type="image/png")


@app.get("/api/library/artists")
def api_library_artists(unverified: bool = False, q: str = ""):
    sync_catalog()
    artists = list_artists(unverified_only=unverified, q=q)
    return {"total": len(artists), "library_total": track_count(), "artists": artists}


@app.get("/api/library/stats")
def api_library_stats():
    counts = library_counts()
    return {
        "artists": counts["artists"],
        "albums": counts["albums"],
        "tracks": counts["tracks"],
        "verified": counts["verified"],
        "top_tracks": top_tracks(),
        "top_artists": top_artists(),
        "recent_plays": recent_plays(),
    }


@app.get("/api/catalog/tables")
def api_catalog_tables():
    return {"tables": list_catalog_tables()}


@app.get("/api/catalog/tables/{name}")
def api_catalog_table(
    name: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    q: str = Query(default=""),
):
    page = catalog_table_page(name, offset=offset, limit=limit, q=q)
    if page is None:
        raise HTTPException(status_code=404, detail="Table not found")
    return page


@app.post("/api/plays")
def api_record_play(body: PlayBody):
    if not record_play(body.song_id):
        raise HTTPException(status_code=404, detail="Song not found")
    return {"ok": True}


@app.get("/api/art/albums/{album_id}")
def api_album_art(album_id: int):
    outcome = ensure_album_art(album_id, mb=_mb)
    path = outcome.get("path")
    if not path:
        raise HTTPException(404, "No artwork")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.post("/api/library/art")
def api_fill_art(
    limit: int = Query(default=50, ge=1, le=200),
    force: bool = False,
):
    sync_catalog()
    return fill_album_art(mb=_mb, limit=limit, force=force)


@app.get("/api/library/albums/{album_id}/art/candidates")
def api_art_candidates(album_id: int, album: str = "", album_artist: str = ""):
    result = list_art_candidates(
        album_id,
        mb=_mb,
        title=album or None,
        artist=album_artist or None,
    )
    if result.get("status") == "missing":
        raise HTTPException(404, "Album not found")
    return {
        "candidates": result.get("candidates") or [],
        "failed": bool(result.get("failed")),
    }


@app.get("/api/library/albums/{album_id}/art/preview")
def api_art_preview(
    album_id: int,
    source: Literal["cache", "sidecar", "embedded"] = Query(...),
):
    outcome = local_art_preview(album_id, source)
    if outcome.get("status") == "invalid":
        raise HTTPException(400, "Unknown cover source")
    path = outcome.get("path")
    if path:
        return FileResponse(
            path,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=120"},
        )
    data = outcome.get("data")
    if data:
        return Response(
            content=data,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=120"},
        )
    raise HTTPException(404, "No artwork")


@app.post("/api/library/albums/{album_id}/art")
def api_apply_album_art(album_id: int, body: AlbumArtPickBody):
    result = apply_art_candidate(
        album_id,
        mb=_mb,
        source=body.source,
        release_id=body.release_id,
        image_id=body.image_id,
    )
    status = result.get("status")
    if status == "missing":
        raise HTTPException(404, "Album not found")
    if status == "invalid":
        raise HTTPException(400, result.get("error") or "Invalid cover choice")
    if status != "present":
        raise HTTPException(502, result.get("error") or "Could not save cover")
    return {"ok": True, "cover": "present", "t": result.get("t")}


@app.get("/api/library/albums")
def api_library_albums(artist_id: int | None = None, unverified: bool = False, q: str = ""):
    sync_catalog()
    albums = list_albums(artist_id, unverified_only=unverified, q=q)
    return {"total": len(albums), "library_total": track_count(), "albums": albums}


@app.post("/api/library/albums/{album_id}/metadata")
def api_album_metadata(album_id: int, body: AlbumMetadataBody):
    fields = body.model_fields_set
    album = body.album.strip() if "album" in fields and body.album is not None else None
    album_artist = (
        body.album_artist.strip() if "album_artist" in fields and body.album_artist is not None else None
    )
    if "album" in fields and not album:
        raise HTTPException(400, "Album title cannot be blank")
    if "album_artist" in fields and not album_artist:
        raise HTTPException(400, "Album artist cannot be blank")
    set_year = "year" in fields
    set_genre = "genre" in fields
    if not any((album, album_artist, set_year, set_genre)) and fields:
        raise HTTPException(400, "No changes")

    rows = query_track_tags(album_id=album_id)
    if not rows:
        raise HTTPException(404, "Album not found")

    new_paths = [path for path, _tags in rows]
    wrote = any((album, album_artist, set_year, set_genre))
    if wrote:
        try:
            new_paths = []
            for path, _tags in rows:
                new_path = apply_album_track_metadata(
                    path,
                    album=album,
                    album_artist=album_artist,
                    year=body.year if set_year else None,
                    set_year=set_year,
                    genre=(body.genre or "").strip() if set_genre else None,
                    set_genre=set_genre,
                )
                new_paths.append(new_path)
        except OSError as e:
            sync_catalog()
            raise HTTPException(409, str(e)) from e
    sync_catalog()
    verified_n = mark_paths_verified(new_paths)
    info = album_for_track_path(new_paths[-1])
    return {"updated": len(rows) if wrote else 0, "verified": verified_n, "album": info}


def _album_is_soundtrack(rows: list[tuple[str, dict]]) -> bool:
    for path, _tags in rows:
        shelf = collection_name(path)
        if shelf and "soundtrack" in shelf_label(shelf).lower():
            return True
    return False


@app.post("/api/library/albums/{album_id}/suggest")
def api_album_suggest(album_id: int, body: AlbumSuggestBody):
    rows = query_track_tags(album_id=album_id)
    if not rows:
        raise HTTPException(404, "Album not found")
    album = (body.album or "").strip() or (rows[0][1].get("album") or "").strip()
    if not album:
        raise HTTPException(400, "Album title cannot be blank")
    album_artist = (body.album_artist or "").strip()
    result = suggest_album(
        album,
        album_artist,
        soundtrack=_album_is_soundtrack(rows),
        mb=_mb,
    )
    if not result.get("ok"):
        raise HTTPException(502, "MusicBrainz request failed")
    return {
        "ok": True,
        "year": result.get("year"),
        "genre": result.get("genre"),
        "release": result.get("release"),
        "artist": result.get("artist"),
        "score": result.get("score"),
        "reason": result.get("reason"),
    }


@app.get("/api/songs")
def api_songs(
    q: str | None = None,
    confidence: str | None = Query(
        default=None,
        description="Comma list: verified,high,medium,low,missing or 'needs_review'",
    ),
    verified: bool | None = None,
    rating: str | None = Query(
        default=None,
        description="love, like, liked_loved, unrated, or disliked",
    ),
    exclude_disliked: bool = False,
    artist_id: int | None = None,
    album_id: int | None = None,
    album_ids: str | None = None,
    artist_ids: str | None = None,
    sort: str = Query(
        default="track",
        pattern="^(track|year|artist|title|confidence|genre|duration|format|album)$",
    ),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
    full: bool = False,
):
    sync_catalog()
    album_id_list = _parse_id_list(album_ids)
    artist_id_list = _parse_id_list(artist_ids)
    play_full = bool(full)
    scoped = (
        album_id is not None
        or artist_id is not None
        or bool(album_id_list)
        or bool(artist_id_list)
        or bool((q or "").strip())
    )

    if scoped:
        meta = load_meta()
        cache = load_cache()
        limit = None if play_full or album_id is not None or album_id_list else 500
        rows = query_track_tags(
            artist_id=artist_id,
            album_id=album_id,
            artist_ids=artist_id_list or None,
            album_ids=album_id_list or None,
            q=q,
            limit=limit,
            rating=rating,
            exclude_disliked=exclude_disliked,
        )
        songs = [build_song_summary(path, tags, meta=meta, cache=cache) for path, tags in rows]
        all_songs = songs
    else:
        all_songs = _list_songs()
        songs = all_songs

    if q and album_id is None and artist_id is None and not album_id_list and not artist_id_list:
        ql = q.lower().strip()
        songs = [
            s
            for s in songs
            if ql in (s["artist"] or "").lower()
            or ql in (s["title"] or "").lower()
            or ql in (s["filename"] or "").lower()
            or ql in (s.get("genre") or "").lower()
            or ql in (s.get("album") or "").lower()
            or ql in (s.get("album_artist") or "").lower()
        ]

    if confidence:
        if confidence.strip().lower() == "needs_review":
            songs = [
                s
                for s in songs
                if not s.get("verified")
                and s.get("confidence") in ("low", "medium", "missing")
            ]
        else:
            allowed = {c.strip().lower() for c in confidence.split(",") if c.strip()}
            songs = [s for s in songs if (s.get("confidence") or "").lower() in allowed]

    if verified is not None:
        songs = [s for s in songs if bool(s.get("verified")) is verified]

    if rating:
        songs = [s for s in songs if song_matches_rating_filter(s.get("rating"), rating)]
    if exclude_disliked:
        songs = [
            s
            for s in songs
            if not song_excluded_for_playback(s.get("rating"), exclude_disliked=True)
        ]

    reverse = order == "desc"

    def sort_key(s: dict) -> Any:
        if sort == "year":
            return (s.get("year") is None, s.get("year") or 0, s["artist"].lower(), s["title"].lower())
        if sort == "artist":
            return (s["artist"].lower(), (s.get("album") or "").lower(), s.get("track_num") or 0, s["title"].lower())
        if sort == "album":
            return ((s.get("album_artist") or s["artist"]).lower(), (s.get("album") or "").lower(), s.get("disc") or 0, s.get("track_num") is None, s.get("track_num") or 0)
        if sort == "title":
            return (s["title"].lower(), s["artist"].lower())
        if sort == "confidence":
            return (
                CONFIDENCE_ORDER.get(s.get("confidence") or "missing", 0),
                s["artist"].lower(),
                s["title"].lower(),
            )
        if sort == "genre":
            return ((s.get("genre") or "").lower(), s["artist"].lower(), s["title"].lower())
        if sort == "duration":
            return (
                s.get("duration_secs") is None,
                s.get("duration_secs") or 0,
                s["artist"].lower(),
            )
        if sort == "format":
            return ((s.get("format") or "").lower(), s["artist"].lower(), s["title"].lower())
        return (s.get("disc") or 0, s.get("track_num") is None, s.get("track_num") or 0, s["title"].lower())

    songs.sort(key=sort_key, reverse=reverse)

    counts: dict[str, int] = {}
    verified_n = 0
    for s in all_songs:
        c = s.get("confidence") or "missing"
        counts[c] = counts.get(c, 0) + 1
        if s.get("verified"):
            verified_n += 1

    shown = songs
    truncated = False
    if not play_full and album_id is None and not album_id_list and len(shown) > 500:
        shown = shown[:500]
        truncated = True

    return {
        "total": len(songs),
        "library_total": track_count(),
        "truncated": truncated,
        "counts": counts,
        "verified": verified_n,
        "songs": [_public_song(s) for s in shown],
    }


@app.get("/api/songs/{song_id}")
def api_song(song_id: str):
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    seed_meta_for_songs([path])
    return _public_song(song_summary(path))


@app.put("/api/songs/{song_id}/rating")
def api_set_song_rating(song_id: str, body: SongRatingBody):
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    try:
        normalized = normalize_rating(body.rating)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not set_track_rating(song_id, normalized):
        raise HTTPException(404, "Song not found")
    sync_catalog()
    return _public_song(song_summary(path))


@app.patch("/api/songs/{song_id}")
def api_patch_song(song_id: str, body: SongPatch):
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")

    summary = song_summary(path)
    year = summary.get("year")
    artist = summary.get("artist")
    title = summary.get("title")
    verified = summary.get("verified", False)
    notes = summary.get("notes", "")

    if body.apply_suggested and summary.get("candidates"):
        year = summary["candidates"][0].get("year", year)
    if body.apply_suggested and summary.get("openai"):
        oi = summary["openai"] or {}
        if oi.get("year") is not None:
            year = oi.get("year", year)
        if oi.get("artist"):
            artist = oi["artist"]
        if oi.get("title"):
            title = oi["title"]

    if body.year is not None:
        year = body.year
    if body.artist is not None and body.artist.strip():
        artist = body.artist.strip()
    if body.title is not None and body.title.strip():
        title = body.title.strip()
    if body.verified is not None:
        verified = body.verified
    if body.notes is not None:
        notes = body.notes

    names_changed = artist != summary.get("artist") or title != summary.get("title")
    album = body.album.strip() if body.album is not None else None
    album_artist = body.album_artist.strip() if body.album_artist is not None else None
    genre = body.genre.strip() if body.genre is not None else None
    shared_changed = album is not None or album_artist is not None or genre is not None

    # If only verifying without year/name change, still require a year when verifying
    if (
        body.year is None
        and not names_changed
        and body.verified is True
        and body.apply_suggested is not True
    ):
        if year is None:
            raise HTTPException(400, "Cannot verify a song with no year")
        meta = load_meta()
        key = summary["meta_key"]
        entry = meta.get(key, {})
        entry.update(
            {
                "artist": summary["artist"],
                "title": summary["title"],
                "year": year,
                "confidence": "verified",
                "verified": True,
                "source": entry.get("source") or summary.get("source") or "user",
                "notes": notes,
                "candidates": entry.get("candidates", summary.get("candidates") or []),
                "openai": entry.get("openai", summary.get("openai")),
                "updated_at": utc_now_iso(),
            }
        )
        meta[key] = entry
        save_meta(meta)
        set_track_verified(path, True)
        return _public_song(song_summary(path, meta=meta))

    # Year/name change (or apply suggested) writes tags + filename.
    # Album, album artist, and genre are tag updates on that same save.
    if body.year is not None or body.apply_suggested or names_changed or shared_changed:
        try:
            updated = apply_metadata_fix(
                path,
                artist=artist,
                title=title,
                year=year,
                verified=True if body.verified is None else verified,
                source="user",
                confidence="verified" if (body.verified is None or verified) else "medium",
                notes=notes,
                candidates=summary.get("candidates") or [],
                openai=summary.get("openai"),
                album=album,
                album_artist=album_artist,
                genre=genre,
            )
        except OSError as e:
            raise HTTPException(409, str(e)) from e
        return _public_song(updated)

    # Notes-only update
    if body.notes is not None:
        meta = load_meta()
        key = summary["meta_key"]
        entry = meta.get(key, {})
        entry["notes"] = notes
        entry["updated_at"] = utc_now_iso()
        meta[key] = entry
        save_meta(meta)
        return _public_song(song_summary(path, meta=meta))

    return _public_song(song_summary(path))


@app.get("/api/media/{song_id}")
@app.get("/api/media/{song_id}.{ext}")
def api_media(request: Request, song_id: str, ext: str | None = None):
    base_id = song_id.split(".", 1)[0] if "." in song_id else song_id
    path = resolve_path_by_id(base_id)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "Song not found")
    mime, _ = mimetypes.guess_type(path)
    if not mime:
        ext = os.path.splitext(path)[1].lower()
        mime = "audio/flac" if ext == ".flac" else "audio/mpeg"
    _note_media_fetch(request, song_id=base_id)
    return FileResponse(path, media_type=mime, filename=os.path.basename(path))


@app.get("/api/status")
def api_status():
    return {
        "openai_configured": openai_configured(),
        "up2stream_host": _player_host(),
    }


@app.get("/api/player")
def api_player():
    return api_player_devices()


@app.get("/api/player/devices")
def api_player_devices():
    cfg = _player_config()
    selected = set(cfg["selected_ids"])
    devices = [_live_device(d, selected, include_eq=True) for d in cfg["devices"]]
    flags = _player_flags()
    reachable = any(d.get("reachable") for d in devices if d["id"] in selected)
    return {
        "devices": devices,
        "host": _player_host(),
        "reachable": reachable,
        **flags,
    }


@app.post("/api/player/devices")
def api_player_devices_add(body: PlayerDeviceBody):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Device name is required")
    try:
        host = normalize_host(body.host)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    cfg = _player_config()
    device = {
        "id": secrets.token_hex(4),
        "name": name,
        "host": host,
        "note": body.note.strip()[:80],
        "yamaha": False,
    }
    cfg["devices"].append(device)
    _assign_yamaha(cfg["devices"], device["id"], bool(body.yamaha))
    if not cfg["selected_ids"]:
        cfg["selected_ids"] = [device["id"]]
    _persist_player_config(cfg)
    return device


@app.put("/api/player/devices/order")
def api_player_devices_order(body: PlayerDeviceOrderBody):
    cfg = _player_config()
    by_id = {d["id"]: d for d in cfg["devices"]}
    if set(body.ids) != set(by_id):
        raise HTTPException(400, "Order must include each device once")
    cfg["devices"] = [by_id[i] for i in body.ids]
    selected_set = set(cfg["selected_ids"])
    cfg["selected_ids"] = [i for i in body.ids if i in selected_set]
    _persist_player_config(cfg)
    return {"ids": body.ids}


@app.put("/api/player/devices/{device_id}")
def api_player_devices_update(device_id: str, body: PlayerDeviceBody):
    cfg = _player_config()
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Device name is required")
    try:
        host = normalize_host(body.host)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    for device in cfg["devices"]:
        if device["id"] == device_id:
            device["name"] = name
            device["host"] = host
            device["note"] = body.note.strip()[:80]
            _assign_yamaha(cfg["devices"], device_id, bool(body.yamaha))
            _persist_player_config(cfg)
            return device
    raise HTTPException(404, "Device not found")


@app.delete("/api/player/devices/{device_id}")
def api_player_devices_delete(device_id: str):
    cfg = _player_config()
    before = len(cfg["devices"])
    cfg["devices"] = [d for d in cfg["devices"] if d["id"] != device_id]
    if len(cfg["devices"]) == before:
        raise HTTPException(404, "Device not found")
    cfg["selected_ids"] = [i for i in cfg["selected_ids"] if i != device_id]
    _persist_player_config(cfg)
    _fetched_ids().discard(device_id)
    return {"ok": True}


@app.put("/api/player/selection")
def api_player_selection(body: PlayerSelectionBody):
    cfg = _player_config()
    ids = {d["id"] for d in cfg["devices"]}
    cfg["selected_ids"] = [i for i in body.ids if i in ids]
    selected = [d for d in cfg["devices"] if d["id"] in set(cfg["selected_ids"])]
    pinned = _pinned_sync_host(selected)
    if pinned:
        cfg["group_host_id"] = pinned["id"]
    elif cfg.get("group_host_id") not in set(cfg["selected_ids"]):
        cfg["group_host_id"] = cfg["selected_ids"][0] if cfg["selected_ids"] else ""
    _persist_player_config(cfg)
    if len(cfg["selected_ids"]) < 2:
        _release_group()
    if _selection_includes_yamaha(cfg):
        threading.Thread(
            target=_prepare_yamaha_if_needed,
            name="yamaha-prepare",
            daemon=True,
        ).start()
    return {"selected_ids": cfg["selected_ids"], "group_host_id": cfg.get("group_host_id")}


@app.put("/api/player/group-host")
def api_player_group_host(body: PlayerGroupHostBody):
    cfg = _player_config()
    if body.id not in {d["id"] for d in cfg["devices"]}:
        raise HTTPException(404, "Device not found")
    if body.id not in cfg["selected_ids"]:
        raise HTTPException(400, "Sync host must be a selected device")
    cfg["group_host_id"] = body.id
    _persist_player_config(cfg)
    return {"group_host_id": body.id}


@app.post("/api/player/play")
def api_player_play(body: PlayerPlayBody):
    path = resolve_path_by_id(body.song_id)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "Song not found")
    media_url = _abs_media_url(body.media_base_url, body.song_id)
    try:
        result = _play_url_on_selected(media_url)
    except HTTPException as exc:
        if exc.status_code == 502:
            _log_house_event(
                "up2stream_error",
                op="play",
                song_id=body.song_id,
                detail=str(exc.detail),
            )
        raise
    remaining, items = _remember_house_play(
        body.song_id, media_url, body.media_base_url, body.queue
    )
    _log_house_event(
        "play",
        song_id=body.song_id,
        media_base_url=body.media_base_url,
        queue_len=len(remaining),
    )
    result["song_id"] = body.song_id
    result["queue"] = remaining
    result["queue_items"] = items
    return result


@app.get("/api/player/library-queue")
def api_get_library_queue():
    return _library_queue_snapshot()


@app.put("/api/player/library-queue")
def api_put_library_queue(body: LibraryQueuePutBody):
    items: list[dict[str, Any]] = []
    for entry in body.items:
        norm = _normalize_library_queue_item(entry)
        if norm:
            items.append(norm)
    index = body.index
    if not items:
        index = -1
    elif index < -1:
        index = -1
    elif index >= len(items):
        index = len(items) - 1
    with _library_queue_lock:
        current = _load_library_queue_file()
        if body.revision != current["revision"]:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Queue revision mismatch",
                    "revision": current["revision"],
                    "items": current["items"],
                    "index": current["index"],
                },
            )
        new_state = {
            "items": items,
            "index": index,
            "revision": int(current["revision"]) + 1,
            "updated_at": time.time(),
        }
        _save_library_queue(new_state)
        return new_state


@app.post("/api/player/queue")
def api_player_queue(body: PlayerQueueBody):
    raw: list | None = list(body.items) if body.items else body.song_ids
    with _player_lock:
        current = _player_state.get("song_id")
    items = _hydrate_queue_items(_remaining_queue_items(current, _parse_queue_entries(raw)))
    ids = [item["id"] for item in items]
    with _player_lock:
        current = _player_state.get("song_id")
        items = _remaining_queue_items(current, items)
        ids = [item["id"] for item in items]
        _player_state["queue_ids"] = ids
        _player_state["queue_items"] = items
    return {"ok": True, "song_id": current, "queue": ids, "queue_items": items}


@app.post("/api/player/pause")
def api_player_pause():
    target = _transport_target()
    try:
        up2_pause(target["host"])
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return {"ok": True, "device_ids": [target["id"]], "errors": []}


@app.post("/api/player/resume")
def api_player_resume():
    target = _transport_target()
    try:
        up2_resume(target["host"])
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return {"ok": True, "device_ids": [target["id"]], "errors": []}


@app.post("/api/player/stop")
def api_player_stop(body: PlayerStopBody | None = None):
    body = body or PlayerStopBody()
    target = _transport_target()
    try:
        up2_stop(target["host"])
    except Up2StreamError as e:
        if not body.ungroup:
            raise _player_http_error(e) from e
    if body.ungroup or len(_selected_devices()) < 2:
        _release_group()
    youtube_stop_stream()
    _clear_house_library()
    return {"ok": True, "device_ids": [target["id"]], "errors": []}


@app.post("/api/player/seek")
def api_player_seek(body: PlayerSeekBody):
    target = _transport_target()
    try:
        up2_seek(target["host"], body.seconds)
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return {"ok": True, "device_ids": [target["id"]], "errors": [], "seconds": body.seconds}


@app.post("/api/player/volume")
def api_player_volume(body: PlayerVolumeBody):
    device = _device_by_id(body.device_id)
    selected = _selected_devices()
    host = _group_host_device(selected) if len(selected) >= 2 else None
    try:
        if host and device["id"] != host["id"] and device["id"] in {d["id"] for d in selected}:
            volume = up2_set_slave_volume(host["host"], device["host"], body.volume)
        else:
            volume = up2_set_volume(device["host"], body.volume)
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return {"ok": True, "device_id": device["id"], "volume": volume}


@app.post("/api/player/mute")
def api_player_mute(body: PlayerMuteBody):
    device = _device_by_id(body.device_id)
    selected = _selected_devices()
    host = _group_host_device(selected) if len(selected) >= 2 else None
    try:
        if host and device["id"] != host["id"] and device["id"] in {d["id"] for d in selected}:
            muted = up2_set_slave_mute(host["host"], device["host"], body.mute)
        else:
            muted = up2_set_mute(device["host"], body.mute)
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return {"ok": True, "device_id": device["id"], "mute": muted}


@app.post("/api/player/tone")
def api_player_tone(body: PlayerToneBody):
    if body.bass is None and body.treble is None:
        raise HTTPException(400, "bass or treble is required")
    device = _device_by_id(body.device_id)
    out: dict[str, Any] = {"ok": True, "device_id": device["id"]}
    try:
        if body.bass is not None:
            out["bass"] = set_eq(device["host"], "bass", body.bass)
        if body.treble is not None:
            if body.bass is not None:
                time.sleep(EQ_GAP_SECS)
            out["treble"] = set_eq(device["host"], "treble", body.treble)
    except Up2StreamError as e:
        raise _player_http_error(e) from e
    return out


@app.get("/api/player/playback")
def api_player_playback():
    flags = _player_flags()
    selected = _selected_devices()
    selected_ids = {d["id"] for d in selected}
    live = [_live_device(d, selected_ids) for d in selected]
    host = _group_host_device(selected) if len(selected) >= 2 else (selected[0] if selected else None)
    primary = next((d for d in live if host and d["id"] == host["id"]), live[0] if live else None)
    out = {
        "host": _player_host(),
        "reachable": any(d.get("reachable") for d in live),
        "devices": live,
        "status": "stop",
        "position_secs": 0.0,
        "duration_secs": None,
        **flags,
    }
    if primary:
        out["status"] = primary.get("status") or "stop"
        out["position_secs"] = primary.get("position_secs") or 0.0
        out["duration_secs"] = primary.get("duration_secs")
        if primary.get("reachable") is False:
            out["error"] = primary.get("error")
            out["reachable"] = False
    elif not selected:
        out["reachable"] = False
        out["error"] = "Select at least one UP2STREAM device"
    return out


def _yamaha_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, YamahaError):
        return HTTPException(502, str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(400, str(exc))
    return HTTPException(502, str(exc))


@app.get("/api/yamaha")
def api_yamaha():
    try:
        return yamaha_status()
    except YamahaError as e:
        raise _yamaha_http_error(e) from e


@app.post("/api/yamaha/input")
def api_yamaha_input(body: YamahaInputBody):
    try:
        return yamaha_set_input(body.input)
    except (YamahaError, ValueError) as e:
        raise _yamaha_http_error(e) from e


@app.post("/api/yamaha/power")
def api_yamaha_power(body: YamahaPowerBody):
    try:
        return yamaha_set_power(body.on)
    except YamahaError as e:
        raise _yamaha_http_error(e) from e


@app.post("/api/yamaha/program")
def api_yamaha_program(body: YamahaProgramBody):
    try:
        return yamaha_set_program(body.program)
    except (YamahaError, ValueError) as e:
        raise _yamaha_http_error(e) from e


@app.post("/api/yamaha/volume")
def api_yamaha_volume(body: YamahaVolumeBody):
    try:
        return yamaha_set_volume(body.volume)
    except (YamahaError, ValueError) as e:
        raise _yamaha_http_error(e) from e


def _play_url_on_selected(url: str) -> dict:
    youtube_stop_stream()
    selected = _require_selected_devices()
    if len(selected) >= 2:
        host, _guests = _ensure_group()
        _prepare_yamaha_if_needed()
        try:
            up2_play(host["host"], url)
        except Up2StreamError as e:
            raise _player_http_error(e) from e
        return {"ok": True, "device_ids": [host["id"]], "errors": [], "group_host_id": host["id"]}
    _release_group()
    _prepare_yamaha_if_needed()
    return _run_on_selected(lambda d: up2_play(d["host"], url))


@app.get("/api/radio/search")
def api_radio_search(q: str = ""):
    try:
        return {"stations": radio_search(q)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RadioError as e:
        raise HTTPException(502, str(e)) from e


@app.get("/api/radio/favorites")
def api_radio_favorites():
    return {"stations": radio_favorites()}


@app.post("/api/radio/favorites")
def api_radio_favorites_add(body: RadioFavoriteBody):
    try:
        station = radio_add_favorite(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return station


@app.delete("/api/radio/favorites/{favorite_id}")
def api_radio_favorites_delete(favorite_id: str):
    try:
        radio_remove_favorite(favorite_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


@app.post("/api/radio/play")
def api_radio_play(body: RadioPlayBody):
    try:
        url = radio_stream_url(body.stream_url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    hls = radio_is_hls(url, body.hls)
    if body.output == "up2stream" and hls:
        raise HTTPException(400, "This station uses HLS and cannot play on the speakers")
    radio_register_click(body.stationuuid)
    result: dict[str, Any] = {
        "name": body.name,
        "stream_url": url,
        "hls": hls,
        "output": body.output,
    }
    if body.output == "up2stream":
        _clear_house_library()
        result.update(_play_url_on_selected(url))
    return result


def _library_year(tags: dict) -> int | None:
    text = str(tags.get("date") or tags.get("originalyear") or "").strip()
    if len(text) >= 4 and text[:4].isdigit():
        year = int(text[:4])
        if 1900 <= year <= 2100:
            return year
    return None


def _library_match_songs() -> list[dict]:
    """Artist/title rows for fuzzy radio matching. Rebuilt at most once a minute."""
    global _match_songs_cache
    now = time.monotonic()
    cached_at, cached = _match_songs_cache
    if cached and now - cached_at < 60:
        return cached
    songs = []
    for _path, tags in query_track_tags():
        songs.append(
            {
                "artist": tags.get("artist") or "",
                "title": tags.get("title") or "",
                "album": tags.get("album") or "",
                "year": _library_year(tags),
                "album_id": tags.get("album_id"),
                "cover": tags.get("cover"),
            }
        )
    _match_songs_cache = (now, songs)
    return songs


def _present_radio_track(raw: dict) -> dict:
    """Prefer a library hit when the station's cart title is a shortened form."""
    query_artist = raw.get("artist") or ""
    query_title = raw.get("title") or ""
    match = find_best_match(query_artist, query_title, _library_match_songs())
    artist = query_artist
    title = query_title
    album = ""
    year = None
    art = ""
    matched = False
    if match:
        matched = True
        artist = match.get("artist") or artist
        title = match.get("title") or title
        album = match.get("album") or ""
        year = match.get("year")
        album_id = match.get("album_id")
        if match.get("cover") == "present" and album_id:
            art = f"/api/art/albums/{int(album_id)}"
    performance_id = raw.get("performance_id") or ""
    if not art and performance_id and raw.get("image_url"):
        art = f"/api/radio/now-playing/art/{performance_id}"
    return {
        "performance_id": performance_id,
        "artist": artist,
        "title": title,
        "query_artist": query_artist,
        "query_title": query_title,
        "album": album,
        "year": year,
        "started_at": raw.get("started_at") or "",
        "art": art,
        "matched": matched,
    }


@app.get("/api/radio/now-playing")
def api_radio_now_playing(stream_url: str = ""):
    try:
        url = radio_stream_url(stream_url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    source = radio_resolve_now_playing(url)
    if not source:
        return {"available": False, "track": None}
    try:
        raw = radio_fetch_now_playing(source)
    except RadioError as e:
        raise HTTPException(502, str(e)) from e
    if not raw:
        return {"available": True, "track": None}
    return {"available": True, "track": _present_radio_track(raw)}


@app.post("/api/radio/library-check")
def api_radio_library_check(body: RadioLibraryCheckBody):
    match = find_best_match(body.artist, body.title, _library_match_songs())
    if match:
        return {
            "found": True,
            "song": {
                "artist": match.get("artist") or "",
                "title": match.get("title") or "",
                "album": match.get("album") or "",
                "year": match.get("year"),
            },
        }
    buy_artist = body.artist.strip()
    buy_title = body.title.strip()
    if body.add:
        try:
            completed = _mb.complete_cart_title(buy_artist, buy_title)
        except Exception:
            completed = None
        if completed:
            buy_title = completed
        try:
            item, added = add_to_buy(buy_artist, buy_title, body.station)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"found": False, "added": added, "item": item}
    try:
        completed = _mb.complete_cart_title(buy_artist, buy_title)
    except Exception:
        completed = None
    if completed:
        buy_title = completed
    return {
        "found": False,
        "added": False,
        "buy_artist": buy_artist,
        "buy_title": buy_title,
    }


@app.get("/api/library/to-buy")
def api_to_buy():
    return {"items": list_to_buy()}


@app.delete("/api/library/to-buy/{item_id}")
def api_to_buy_delete(item_id: int):
    if not remove_to_buy(item_id):
        raise HTTPException(404, "Not on the buy list")
    return {"ok": True}


@app.get("/api/radio/now-playing/art/{performance_id}")
def api_radio_now_playing_art(performance_id: str):
    try:
        ctype, body = radio_now_playing_art(performance_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    except RadioError as e:
        raise HTTPException(502, str(e)) from e
    return Response(
        content=body,
        media_type=ctype,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/youtube/search")
def api_youtube_search(q: str = ""):
    try:
        return {"videos": youtube_search(q)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except YouTubeError as e:
        raise HTTPException(502, str(e)) from e


@app.post("/api/youtube/play")
def api_youtube_play(body: YouTubePlayBody):
    if body.output == "up2stream":
        _require_selected_devices()
    video_id = (body.video_id or "").strip()
    url = (body.url or "").strip()
    if not video_id and not url:
        raise HTTPException(400, "Paste a YouTube link or choose a search result")
    try:
        item = youtube_prepare_id(video_id) if video_id else youtube_prepare(url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except YouTubeError as e:
        raise HTTPException(502, str(e)) from e
    file_path = f"/api/youtube/media/{item['id']}.{item['ext']}"
    speaker_stream = bool(item.get("speaker_stream"))
    result: dict[str, Any] = {
        "id": item["id"],
        "title": item["title"],
        "channel": item["channel"],
        "duration_secs": item["duration_secs"],
        "media_path": file_path,
        "speaker_stream": speaker_stream,
        "output": body.output,
    }
    if body.output == "up2stream":
        speaker_path = f"/api/youtube/stream/{item['id']}" if speaker_stream else file_path
        media_url = f"{_media_origin(body.media_base_url)}{speaker_path}"
        _clear_house_library()
        result.update(_play_url_on_selected(media_url))
        with _player_lock:
            _player_state["song_id"] = None
            _player_state["media_url"] = media_url
            _player_state["fetched_ids"] = set()
    return result


@app.get("/api/youtube/media/{video_id}")
@app.get("/api/youtube/media/{video_id}.{ext}")
def api_youtube_media(request: Request, video_id: str, ext: str | None = None):
    try:
        path = youtube_media_path(video_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "Video not found")
    actual = os.path.splitext(path)[1].lstrip(".").lower()
    if ext and ext.lower() != actual:
        raise HTTPException(404, "Video not found")
    mime, _ = mimetypes.guess_type(path)
    if not mime:
        ext = os.path.splitext(path)[1].lower()
        mime = "audio/mp4" if ext == ".m4a" else "audio/mpeg"
    _note_media_fetch(request)
    return FileResponse(path, media_type=mime, filename=os.path.basename(path))


def _youtube_stream_start(video_id: str, seconds: float) -> float:
    try:
        item = youtube_cached(video_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not item or not item.get("speaker_stream"):
        raise HTTPException(404, "Video not found")
    start = max(0.0, float(seconds or 0))
    duration = item.get("duration_secs")
    if duration and start >= duration:
        start = max(0.0, float(duration) - 1)
    return start


@app.get("/api/youtube/stream/{video_id}")
async def api_youtube_stream(request: Request, video_id: str, start: float = 0):
    offset = _youtube_stream_start(video_id, start)
    try:
        proc = youtube_begin_stream(video_id, offset)
    except YouTubeError as e:
        raise HTTPException(502, str(e)) from e
    _note_media_fetch(request)

    async def chunks():
        try:
            while True:
                if await request.is_disconnected():
                    break
                data = await asyncio.to_thread(youtube_read_chunk, proc)
                if data is None:
                    continue
                if not data:
                    break
                yield data
        finally:
            youtube_end_stream(proc)

    return StreamingResponse(
        chunks(),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "Accept-Ranges": "none"},
    )


@app.post("/api/youtube/seek")
def api_youtube_seek(body: YouTubeSeekBody):
    start = _youtube_stream_start(body.video_id, body.seconds)
    media_url = (
        f"{_media_origin(body.media_base_url)}"
        f"/api/youtube/stream/{body.video_id}?start={start:.1f}"
    )
    _clear_house_library()
    result = _play_url_on_selected(media_url)
    with _player_lock:
        _player_state["song_id"] = None
        _player_state["media_url"] = media_url
        _player_state["fetched_ids"] = set()
    result["seconds"] = start
    return result


def _about_payload(summary: dict, note: dict, *, cached: bool) -> dict:
    return {
        "ok": True,
        "cached": cached,
        "title": summary.get("title") or "",
        "artist_name": summary.get("artist") or "",
        "album": summary.get("album") or "",
        "year": summary.get("year"),
        "song": note.get("song") or "",
        "artist": note.get("artist") or "",
        "confidence": note.get("confidence") or "low",
    }


@app.post("/api/songs/{song_id}/about")
def api_song_about(song_id: str):
    """Return a stored background note, or fetch one once and save it on the track."""
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    summary = song_summary(path)
    stored = load_track_about(song_id)
    if stored:
        return _about_payload(summary, stored, cached=True)
    if not openai_configured():
        raise HTTPException(400, "OpenAI is not configured")
    result = about_track(
        summary.get("artist") or "",
        summary.get("title") or "",
        album=summary.get("album") or "",
        year=summary.get("year"),
    )
    if not result.get("ok"):
        reason = result.get("reason") or ""
        if reason in ("missing_api_key", "openai_package_missing"):
            raise HTTPException(400, "OpenAI is not configured")
        raise HTTPException(502, "Could not get track info")
    save_track_about(song_id, result.get("song") or "", result.get("artist") or "", result.get("confidence") or "low")
    return _about_payload(summary, result, cached=False)


@app.post("/api/songs/{song_id}/suggest")
def api_song_suggest(song_id: str, body: SongSuggestBody):
    """Return a MusicBrainz year suggestion. Does not write tags, cache, or songs_meta."""
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    artist = " ".join((body.artist or "").split())
    title = " ".join((body.title or "").split())
    if not artist or not title:
        raise HTTPException(400, "Artist and title are required")
    result = lookup_year(
        artist,
        title,
        mb=_mb,
        use_cache=False,
        write_cache=False,
    )
    if not result.get("ok"):
        raise HTTPException(502, "MusicBrainz request failed")
    candidates = [
        {
            "year": cand.get("year"),
            "score": cand.get("score"),
            "title": cand.get("title") or "",
            "artist": cand.get("artist") or "",
            "release_hint": cand.get("release_hint") or "",
        }
        for cand in (result.get("candidates") or [])
    ]
    return {
        "ok": True,
        "year": result.get("year"),
        "confidence": result.get("confidence"),
        "reason": result.get("reason"),
        "candidates": candidates,
    }


@app.post("/api/songs/{song_id}/lookup")
def api_lookup_song(song_id: str, body: LookupBody | None = None):
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    body = body or LookupBody()
    result = run_combined_lookup(path, mb=_mb, force=body.force)
    lookup = result.get("lookup") or {}
    return {
        "skipped": result.get("skipped", False),
        "reason": result.get("reason"),
        "applied": result.get("applied", False),
        "openai_configured": openai_configured(),
        "lookup": {
            "year": lookup.get("year"),
            "confidence": lookup.get("confidence"),
            "source": lookup.get("source"),
            "reason": lookup.get("reason"),
            "mb_year": lookup.get("mb_year"),
            "openai_year": lookup.get("openai_year"),
            "artist": lookup.get("artist"),
            "title": lookup.get("title"),
            "candidates": lookup.get("candidates") or [],
            "openai": lookup.get("openai"),
            "auto_apply": lookup.get("auto_apply", False),
            "ok": lookup.get("ok"),
        }
        if lookup
        else None,
        "song": _public_song(result["song"]),
    }


@app.post("/api/lookup/batch")
def api_lookup_batch(
    limit: int = Query(default=25, ge=1, le=200),
    force: bool = False,
):
    """Look up a batch of unverified songs (MusicBrainz + OpenAI)."""
    songs = _list_songs()
    targets = [
        s
        for s in songs
        if (force or not s.get("verified"))
        and (
            force
            or s.get("confidence") in ("low", "medium", "missing")
            or not s.get("candidates")
        )
    ]
    targets.sort(
        key=lambda s: (
            CONFIDENCE_ORDER.get(s.get("confidence") or "missing", 0),
            s["artist"].lower(),
        )
    )
    targets = targets[:limit]

    results = []
    applied_n = 0
    for s in targets:
        path = resolve_path_by_id(s["id"])
        if not path:
            continue
        # Re-resolve after prior renames in the batch
        out = run_combined_lookup(path, mb=_mb, force=force)
        if out.get("skipped"):
            continue
        lookup = out.get("lookup") or {}
        song = out.get("song") or {}
        if out.get("applied"):
            applied_n += 1
        results.append(
            {
                "id": song.get("id") or s["id"],
                "artist": song.get("artist") or s["artist"],
                "title": song.get("title") or s["title"],
                "year": lookup.get("year"),
                "confidence": lookup.get("confidence"),
                "reason": lookup.get("reason"),
                "source": lookup.get("source"),
                "applied": out.get("applied", False),
                "mb_year": lookup.get("mb_year"),
                "openai_year": lookup.get("openai_year"),
            }
        )

    return {
        "processed": len(results),
        "applied": applied_n,
        "openai_configured": openai_configured(),
        "results": results,
    }


@app.post("/api/genre/batch")
def api_genre_batch(
    limit: int = Query(default=25, ge=1, le=500),
    force: bool = False,
):
    """Fill genres from MusicBrainz official genres only (no OpenAI / zero tokens).

    With force=true, overwrites existing genre tags (clears when MB has none).
    Targets are ordered: suspicious leftover genres, then blanks, then the rest.
    """
    songs = _list_songs()
    targets = [
        s
        for s in songs
        if force or not (s.get("genre") or "").strip()
    ]

    def _genre_priority(s: dict) -> tuple:
        g = (s.get("genre") or "").strip()
        if is_suspicious_genre(g):
            bucket = 0
        elif not g:
            bucket = 1
        else:
            bucket = 2
        return (bucket, s["artist"].lower(), s["title"].lower())

    targets.sort(key=_genre_priority)
    targets = targets[:limit]

    lookup = GenreLookup(mb=_mb)
    results = []
    applied_n = 0
    skipped_n = 0
    failed_n = 0

    for s in targets:
        path = resolve_path_by_id(s["id"])
        if not path or not os.path.isfile(path):
            failed_n += 1
            results.append(
                {
                    "id": s["id"],
                    "artist": s["artist"],
                    "title": s["title"],
                    "applied": False,
                    "skipped": False,
                    "reason": "missing_file",
                    "genre": None,
                    "source": None,
                }
            )
            continue

        try:
            out = fill_genre_for_path(path, lookup=lookup, force=force)
        except Exception as e:
            failed_n += 1
            results.append(
                {
                    "id": s["id"],
                    "artist": s["artist"],
                    "title": s["title"],
                    "applied": False,
                    "skipped": False,
                    "reason": f"error:{e}",
                    "genre": None,
                    "source": None,
                }
            )
            continue

        song = out.get("song") or {}
        if out.get("applied"):
            applied_n += 1
        elif out.get("skipped"):
            skipped_n += 1
        elif out.get("reason") in ("mb_error", "missing_file"):
            failed_n += 1
        else:
            # no_genre / soft miss
            failed_n += 1

        results.append(
            {
                "id": song.get("id") or s["id"],
                "artist": song.get("artist") or s["artist"],
                "title": song.get("title") or s["title"],
                "applied": out.get("applied", False),
                "skipped": out.get("skipped", False),
                "reason": out.get("reason"),
                "genre": out.get("genre") or song.get("genre"),
                "source": out.get("source"),
            }
        )

    # Library-wide remaining counts after this batch
    remaining = _list_songs()
    remaining_junk = sum(1 for s in remaining if is_suspicious_genre(s.get("genre")))
    remaining_blank = sum(1 for s in remaining if not (s.get("genre") or "").strip())

    return {
        "processed": len(results),
        "applied": applied_n,
        "skipped": skipped_n,
        "failed": failed_n,
        "remaining_junk": remaining_junk,
        "remaining_blank": remaining_blank,
        "results": results,
    }


@app.post("/api/library/rescan")
def api_library_rescan(
    ingest: bool = Query(
        default=True,
        description="If true, mark newly detected files as added. Tags are not changed.",
    ),
):
    """
    Detect files in music/ not yet through Rescan/Ingest.
    New files are indexed and marked ingested. Tags are left as they are.
    """
    sync_catalog()
    new_paths = list_new_song_paths()
    flat_paths = [path for path in new_paths if not is_nested_track(path)]
    duplicates = find_duplicate_paths(flat_paths)

    if not new_paths:
        # Still refresh summaries so deleted files drop out of the index
        songs = _list_songs()
        needing = sum(
            1
            for s in songs
            if not s.get("verified")
            and s.get("confidence") in ("low", "medium", "missing")
        )
        return {
            "new_count": 0,
            "ingested": ingest,
            "year_looked_up": 0,
            "year_applied": 0,
            "genre_applied": 0,
            "needing_review": needing,
            "duplicates": [],
            "new_songs": [],
            "skipped_unsupported": 0,
        }

    # Record new files without rewriting their tags.
    seed_meta_for_songs(flat_paths)
    get_library_summaries()

    new_songs_out: list[dict] = []
    finalized_paths: list[str] = []
    for path in new_paths:
        if not os.path.isfile(path):
            continue
        new_songs_out.append(_public_song(song_summary(path)))
        finalized_paths.append(path)
    if ingest:
        mark_paths_ingested(finalized_paths)

    songs = _list_songs()
    needing = sum(
        1
        for s in songs
        if not s.get("verified")
        and s.get("confidence") in ("low", "medium", "missing")
    )

    return {
        "new_count": len(new_paths),
        "ingested": ingest,
        "year_looked_up": 0,
        "year_applied": 0,
        "genre_applied": 0,
        "needing_review": needing,
        "duplicates": [
            {
                "filename": d["filename"],
                "artist": d["artist"],
                "title": d["title"],
                "existing_filename": d["existing_filename"],
            }
            for d in duplicates
        ],
        "new_songs": new_songs_out,
    }


@app.post("/api/apply/high-confidence")
def api_apply_high_confidence(body: BatchApplyBody):
    """Apply suggested years for unverified songs at/above min confidence."""
    songs = _list_songs()
    min_rank = CONFIDENCE_ORDER[body.min_confidence]
    eligible = []
    for s in songs:
        if s.get("verified"):
            continue
        conf = s.get("confidence") or "missing"
        if CONFIDENCE_ORDER.get(conf, 0) < min_rank:
            continue
        if s.get("year") is None:
            continue
        # Only apply machine suggestions, not already-user
        if s.get("source") not in ("mb", "meta", "openai", "mb+openai"):
            continue
        eligible.append(s)

    if body.dry_run:
        return {
            "dry_run": True,
            "count": len(eligible),
            "songs": [
                {
                    "id": s["id"],
                    "artist": s["artist"],
                    "title": s["title"],
                    "year": s["year"],
                    "confidence": s["confidence"],
                }
                for s in eligible
            ],
        }

    applied = []
    errors = []
    for s in eligible:
        path = resolve_path_by_id(s["id"])
        if not path:
            continue
        try:
            updated = apply_year_fix(
                path,
                year=s["year"],
                verified=True,
                source="mb",
                confidence="verified",
                notes=s.get("notes") or "",
                candidates=s.get("candidates") or [],
            )
            applied.append(_public_song(updated))
        except Exception as e:
            errors.append({"id": s["id"], "error": str(e)})

    return {
        "dry_run": False,
        "count": len(applied),
        "applied": applied,
        "errors": errors,
    }


_kick_house_queue()
_log_house_event("service_start", pid=os.getpid())


def main():
    import uvicorn

    # Local default: loopback + reload. On a server, set HOST=0.0.0.0 and RELOAD=0
    # (or use the systemd unit in deploy/).
    host = (os.environ.get("HOST") or "127.0.0.1").strip() or "127.0.0.1"
    port = int((os.environ.get("PORT") or "8765").strip() or "8765")
    reload = (os.environ.get("RELOAD") or "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    uvicorn.run("webapp:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    main()
