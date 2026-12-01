"""Linkplay / Arylic UP2STREAM HTTP API client."""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

HOST_RE = re.compile(
    r"^(?:(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*)(?::\d{1,5})?$"
)
# Input / streaming modes that are not local HTTP URL playback.
NON_WIFI_MODES = {"1", "2", "31", "40", "41", "43", "47", "51"}
TCP_PORT = 8899
TCP_HEADER = b"\x18\x96\x18\x20"
EQ_RE = re.compile(r"EQ:(bass|treble):(\d+)", re.I)
EQ_GAP_SECS = 0.2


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


def _tcp_packet(payload: bytes) -> bytes:
    length = len(payload)
    checksum = sum(payload) & 0xFFFFFFFF
    return (
        TCP_HEADER
        + length.to_bytes(4, "little")
        + checksum.to_bytes(4, "little")
        + bytes(8)
        + payload
    )


def _parse_tcp_payloads(buf: bytes) -> list[str]:
    msgs: list[str] = []
    i = 0
    n = len(buf)
    while i + 20 <= n:
        if buf[i : i + 4] != TCP_HEADER:
            i += 1
            continue
        plen = int.from_bytes(buf[i + 4 : i + 8], "little")
        end = i + 20 + plen
        if plen < 0 or end > n:
            break
        msgs.append(buf[i + 20 : end].decode("utf-8", errors="replace"))
        i = end
    return msgs


def _tcp_command(host: str, payload: str, timeout: float = 2.5, wait: float = 0.7) -> list[str]:
    ip = _ip_only(host)
    packet = _tcp_packet(payload.encode("ascii"))
    try:
        with socket.create_connection((ip, TCP_PORT), timeout=timeout) as sock:
            sock.settimeout(wait)
            sock.sendall(packet)
            buf = b""
            deadline = time.time() + wait
            while time.time() < deadline:
                try:
                    chunk = sock.recv(256)
                except TimeoutError:
                    break
                except socket.timeout:
                    break
                if not chunk:
                    break
                buf += chunk
                deadline = min(deadline, time.time() + 0.25)
    except OSError as e:
        raise Up2StreamError(f"UP2STREAM TCP unreachable: {e}") from e
    return _parse_tcp_payloads(buf)


def _parse_eq(payloads: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for payload in payloads:
        for match in EQ_RE.finditer(payload):
            band = match.group(1).lower()
            try:
                value = max(0, min(10, int(match.group(2))))
            except ValueError:
                continue
            out[band] = value
    return out


def get_eq(host: str, timeout: float = 2.5) -> dict[str, int]:
    payloads = _tcp_command(host, "MCU+PAS+EQGet&", timeout=timeout, wait=0.8)
    eq = _parse_eq(payloads)
    if "bass" not in eq or "treble" not in eq:
        raise Up2StreamError("UP2STREAM EQ not available")
    return {"bass": eq["bass"], "treble": eq["treble"]}


def set_eq(host: str, band: str, value: int, timeout: float = 2.5) -> int:
    name = (band or "").strip().lower()
    if name not in ("bass", "treble"):
        raise ValueError("EQ band must be bass or treble")
    v = max(0, min(10, int(value)))
    payloads = _tcp_command(host, f"MCU+PAS+EQSet:{name}:{v:02d}&", timeout=timeout, wait=0.5)
    parsed = _parse_eq(payloads)
    return parsed.get(name, v)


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
