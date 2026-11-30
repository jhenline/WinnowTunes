"""Linkplay / Arylic UP2STREAM HTTP API client."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

HOST_RE = re.compile(
    r"^(?:(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*)(?::\d{1,5})?$"
)
# Input / streaming modes that are not local HTTP URL playback.
NON_WIFI_MODES = {"1", "2", "31", "40", "41", "43", "47", "51"}


class Up2StreamError(Exception):
    """Device unreachable or command rejected."""


def normalize_host(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^https?://", "", s, flags=re.I)
    s = s.split("/")[0].strip()
    if not s or not HOST_RE.match(s):
        raise ValueError("Invalid UP2STREAM host")
    if ":" in s:
        host, port = s.rsplit(":", 1)
        if not port.isdigit() or not (1 <= int(port) <= 65535):
            raise ValueError("Invalid UP2STREAM host")
        if host.count(".") == 3:
            _validate_ipv4(host)
    elif s.count(".") == 3 and s.replace(".", "").isdigit():
        _validate_ipv4(s)
    return s


def _validate_ipv4(host: str) -> None:
    parts = host.split(".")
    if len(parts) != 4 or any(not p.isdigit() or int(p) > 255 for p in parts):
        raise ValueError("Invalid UP2STREAM host")


def _command_url(host: str, command: str) -> str:
    query = urllib.parse.urlencode({"command": command}, quote_via=urllib.parse.quote)
    return f"http://{host}/httpapi.asp?{query}"


def request(host: str, command: str, timeout: float = 8.0) -> str:
    url = _command_url(host, command)
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as e:
        raise Up2StreamError(f"UP2STREAM HTTP {e.code}") from e
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        raise Up2StreamError(f"UP2STREAM unreachable: {reason}") from e
    except TimeoutError as e:
        raise Up2StreamError("UP2STREAM timed out") from e
    return body


def _expect_ok(body: str) -> str:
    if body.upper() != "OK":
        raise Up2StreamError(body or "UP2STREAM command failed")
    return body


def play(host: str, url: str) -> str:
    status = get_player_status(host)
    mode = str(status.get("mode") or "")
    if mode in NON_WIFI_MODES:
        _expect_ok(request(host, "setPlayerCmd:switchmode:wifi"))
        time.sleep(0.8)
    try:
        return _expect_ok(request(host, f"setPlayerCmd:play:{url}"))
    except Up2StreamError:
        _expect_ok(request(host, "setPlayerCmd:switchmode:wifi"))
        time.sleep(0.8)
        return _expect_ok(request(host, f"setPlayerCmd:play:{url}"))


def pause(host: str) -> str:
    return _expect_ok(request(host, "setPlayerCmd:pause"))


def resume(host: str) -> str:
    return _expect_ok(request(host, "setPlayerCmd:resume"))


def stop(host: str) -> str:
    return _expect_ok(request(host, "setPlayerCmd:stop"))


def seek(host: str, seconds: float) -> str:
    pos = max(0, int(seconds))
    return _expect_ok(request(host, f"setPlayerCmd:seek:{pos}"))


def set_volume(host: str, volume: int) -> int:
    v = max(0, min(100, int(volume)))
    _expect_ok(request(host, f"setPlayerCmd:vol:{v}"))
    return v


def set_mute(host: str, muted: bool) -> bool:
    flag = 1 if muted else 0
    _expect_ok(request(host, f"setPlayerCmd:mute:{flag}"))
    return bool(flag)


def _ip_only(host: str) -> str:
    return (host or "").split(":")[0]


def join_group(guest_host: str, master_host: str) -> str:
    master_ip = _ip_only(master_host)
    return _expect_ok(
        request(guest_host, f"ConnectMasterAp:JoinGroupMaster:eth{master_ip}:wifi0.0.0.0")
    )


def slave_list(master_host: str) -> list[dict]:
    body = request(master_host, "multiroom:getSlaveList", timeout=4.0)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        raise Up2StreamError(f"Unexpected slave list: {body[:120]}") from e
    if not isinstance(data, dict):
        raise Up2StreamError("Unexpected slave list")
    slaves = data.get("slave_list") or []
    return slaves if isinstance(slaves, list) else []


def ungroup(master_host: str) -> str:
    return _expect_ok(request(master_host, "multiroom:Ungroup"))


def kick_slave(master_host: str, guest_host: str) -> str:
    return _expect_ok(
        request(master_host, f"multiroom:SlaveKickout:{_ip_only(guest_host)}")
    )


def set_slave_volume(master_host: str, guest_host: str, volume: int) -> int:
    v = max(0, min(100, int(volume)))
    _expect_ok(
        request(master_host, f"multiroom:SlaveVolume:{_ip_only(guest_host)}:{v}")
    )
    return v


def set_slave_mute(master_host: str, guest_host: str, muted: bool) -> bool:
    flag = 1 if muted else 0
    _expect_ok(
        request(master_host, f"multiroom:SlaveMute:{_ip_only(guest_host)}:{flag}")
    )
    return bool(flag)


def get_player_status(host: str, timeout: float = 8.0) -> dict:
    body = request(host, "getPlayerStatus", timeout=timeout)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        raise Up2StreamError(f"Unexpected UP2STREAM status: {body[:120]}") from e
    if not isinstance(data, dict):
        raise Up2StreamError("Unexpected UP2STREAM status")
    return data


def playback_snapshot(host: str, timeout: float = 8.0) -> dict:
    data = get_player_status(host, timeout=timeout)
    status = str(data.get("status") or "stop")
    try:
        curpos_ms = float(data.get("curpos") or 0)
    except (TypeError, ValueError):
        curpos_ms = 0.0
    try:
        totlen_ms = float(data.get("totlen") or 0)
    except (TypeError, ValueError):
        totlen_ms = 0.0
    try:
        volume = int(float(data.get("vol") or 0))
        volume = max(0, min(100, volume))
    except (TypeError, ValueError):
        volume = None
    mute_raw = str(data.get("mute") or "0").strip()
    return {
        "reachable": True,
        "status": status,
        "position_secs": curpos_ms / 1000.0,
        "duration_secs": totlen_ms / 1000.0 if totlen_ms > 0 else None,
        "mode": str(data.get("mode") or ""),
        "volume": volume,
        "mute": mute_raw in ("1", "true", "True"),
    }
