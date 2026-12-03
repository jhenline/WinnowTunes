"""Yamaha RX-V673 YNCA client.

Standalone input control. Not used by playback or UP2STREAM.
The receiver accepts one TCP client at a time, so each call opens a short
connection and closes it.
"""

from __future__ import annotations

import re
import socket
import threading
import time

HOST = "192.168.1.66"
PORT = 50000
CONNECT_TIMEOUT = 3.0
# Stop reading once the receiver goes quiet, but never wait longer than this.
READ_BUDGET = 2.0
READ_IDLE = 0.35

_LINE = re.compile(r"^@(?P<unit>[A-Za-z0-9]+):(?P<func>[A-Za-z0-9_-]+)=(?P<value>.*)$")
_INPUT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,20}$")
_lock = threading.Lock()


class YamahaError(Exception):
    """Receiver unreachable or command rejected."""


def _pop_lines(buf: bytearray) -> list[str]:
    lines: list[str] = []
    while True:
        cr = buf.find(b"\r")
        lf = buf.find(b"\n")
        if cr < 0 and lf < 0:
            return lines
        if cr < 0 or (lf >= 0 and lf < cr):
            cut = lf
        else:
            cut = cr
        raw = bytes(buf[:cut])
        drop = cut + 1
        if drop < len(buf) and buf[cut] == 13 and buf[drop] == 10:
            drop += 1
        del buf[:drop]
        text = raw.decode("utf-8", errors="replace").strip()
        if text:
            lines.append(text)


def _exchange(commands: list[str], *, require_reply: bool = True) -> list[str]:
    payload = "".join(f"{command}\r\n" for command in commands).encode("ascii")
    lines: list[str] = []
    buf = bytearray()
    try:
        with socket.create_connection((HOST, PORT), timeout=CONNECT_TIMEOUT) as sock:
            sock.settimeout(READ_IDLE)
            sock.sendall(payload)
            deadline = time.monotonic() + READ_BUDGET
            while time.monotonic() < deadline:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    if lines or buf or not require_reply:
                        break
                    continue
                if not chunk:
                    break
                buf.extend(chunk)
                lines.extend(_pop_lines(buf))
    except TimeoutError as e:
        raise YamahaError("Yamaha receiver timed out") from e
    except OSError as e:
        raise YamahaError(f"Yamaha receiver unreachable: {e}") from e
    tail = bytes(buf).decode("utf-8", errors="replace").strip()
    if tail:
        lines.append(tail)
    if require_reply and not lines:
        raise YamahaError("Yamaha receiver did not respond")
    return lines


def _rows(lines: list[str]) -> list[tuple[str, str, str]]:
    parsed: list[tuple[str, str, str]] = []
    for line in lines:
        match = _LINE.match(line.strip())
        if not match:
            continue
        parsed.append((match.group("unit"), match.group("func"), match.group("value").strip()))
    return parsed


def _inputs_from(rows: list[tuple[str, str, str]]) -> list[dict]:
    inputs: list[dict] = []
    seen: set[str] = set()
    for unit, func, value in rows:
        if unit != "SYS" or not func.startswith("INPNAME"):
            continue
        code = func[len("INPNAME") :]
        if not code or not value or code in seen:
            continue
        seen.add(code)
        inputs.append({"id": code, "name": value})
    return inputs


def _value(rows: list[tuple[str, str, str]], unit: str, func: str) -> str | None:
    found = None
    for row_unit, row_func, value in rows:
        if row_unit == unit and row_func == func and value:
            found = value
    return found


VOL_MIN_DB = -80.5
VOL_MAX_DB = 16.5


def _parse_vol_db(value: str | None) -> float | None:
    text = (value or "").strip()
    if not text or text.lower() in {"mute", "---"}:
        return None
    try:
        raw = float(text)
    except ValueError:
        return None
    if abs(raw) >= 80.6:
        raw = raw / 10.0
    if raw < VOL_MIN_DB - 1 or raw > VOL_MAX_DB + 1:
        return None
    return raw


def _vol_db_to_pct(db: float) -> int:
    span = VOL_MAX_DB - VOL_MIN_DB
    return max(0, min(100, int(round((db - VOL_MIN_DB) / span * 100))))


def _pct_to_vol_db(pct: int) -> float:
    span = VOL_MAX_DB - VOL_MIN_DB
    db = VOL_MIN_DB + max(0, min(100, int(pct))) / 100.0 * span
    return round(db * 2) / 2


def status() -> dict:
    """Power, current input, volume, and the input names configured on the receiver."""
    with _lock:
        lines = _exchange(
            ["@MAIN:PWR=?", "@MAIN:INP=?", "@MAIN:SOUNDPRG=?", "@MAIN:VOL=?", "@SYS:INPNAME=?"]
        )
    rows = _rows(lines)
    power = _value(rows, "MAIN", "PWR")
    current = _value(rows, "MAIN", "INP")
    program = _value(rows, "MAIN", "SOUNDPRG")
    volume_db = _parse_vol_db(_value(rows, "MAIN", "VOL"))
    inputs = _inputs_from(rows)
    if current and all(item["id"].upper() != current.upper() for item in inputs):
        inputs.append({"id": current, "name": current})
    return {
        "host": HOST,
        "reachable": True,
        "power": power,
        "input": current,
        "program": program,
        "volume_db": volume_db,
        "volume": None if volume_db is None else _vol_db_to_pct(volume_db),
        "inputs": inputs,
    }


SOUND_PROGRAMS = {
    "2ch stereo": "2ch Stereo",
    "7ch stereo": "7ch Stereo",
}


def set_program(program: str) -> dict:
    """Select 2ch Stereo or 7ch Stereo. Does not change power."""
    canonical = SOUND_PROGRAMS.get((program or "").strip().lower())
    if not canonical:
        raise ValueError("Unknown sound program")
    result: dict | None = None
    last_error: Exception | None = None
    for _attempt in range(4):
        try:
            with _lock:
                _exchange([f"@MAIN:SOUNDPRG={canonical}"], require_reply=False)
            time.sleep(0.4)
            result = status()
        except YamahaError as exc:
            last_error = exc
            time.sleep(0.4)
            continue
        if (result.get("program") or "").lower() == canonical.lower():
            return result
        time.sleep(0.4)
    current = result.get("program") if result else None
    raise YamahaError(f"Yamaha receiver stayed on {current or 'its current program'}") from last_error


def set_volume(volume: int) -> dict:
    """Set main-zone volume from a 0–100 slider. Does not change power."""
    db = _pct_to_vol_db(volume)
    command = f"@MAIN:VOL={db:.1f}"
    result: dict | None = None
    last_error: Exception | None = None
    for _attempt in range(4):
        try:
            with _lock:
                _exchange([command], require_reply=False)
            time.sleep(0.25)
            result = status()
        except YamahaError as exc:
            last_error = exc
            time.sleep(0.3)
            continue
        current = result.get("volume")
        if current is not None and abs(int(current) - max(0, min(100, int(volume)))) <= 1:
            return result
        time.sleep(0.3)
    raise YamahaError("Yamaha receiver did not change volume") from last_error


def set_power(on: bool) -> dict:
    """Turn the main zone on, or put it in standby. Confirms the new state."""
    command = "@MAIN:PWR=On" if on else "@MAIN:PWR=Standby"
    result: dict | None = None
    last_error: Exception | None = None
    for _attempt in range(4):
        try:
            with _lock:
                _exchange([command], require_reply=False)
            time.sleep(1.0 if on else 0.8)
            result = status()
        except YamahaError as exc:
            last_error = exc
            time.sleep(0.6)
            continue
        powered = (result.get("power") or "").lower() == "on"
        if powered == on:
            return result
        time.sleep(0.6)
    if on:
        raise YamahaError("Yamaha receiver did not power on") from last_error
    raise YamahaError("Yamaha receiver did not power off") from last_error


def set_input(code: str) -> dict:
    """Select a main-zone input. Powers the zone on first when it is in standby."""
    raw = (code or "").strip()
    if not _INPUT_CODE.match(raw):
        raise ValueError("Unknown input")
    current = status()
    known = {item["id"].upper(): item["id"] for item in current["inputs"]}
    canonical = known.get(raw.upper())
    if not canonical:
        raise ValueError(f"Unknown input: {raw}")
    power = (current.get("power") or "").lower()
    woke = False
    result = current
    last_error: Exception | None = None
    for _attempt in range(4):
        try:
            with _lock:
                if power != "on" and not woke:
                    # The RX-V673 accepts power-on from standby and sends no reply.
                    _exchange(["@MAIN:PWR=On"], require_reply=False)
                    woke = True
                    time.sleep(1.0)
                lines = _exchange([f"@MAIN:INP={canonical}"], require_reply=False)
        except YamahaError as exc:
            last_error = exc
            time.sleep(0.8)
            continue
        reported = _value(_rows(lines), "MAIN", "INP")
        try:
            result = status()
        except YamahaError as exc:
            last_error = exc
            time.sleep(0.8)
            continue
        powered = (result.get("power") or "").lower() == "on"
        selected = (result.get("input") or "").upper() == canonical.upper()
        if powered and selected:
            if reported:
                result["input"] = reported
            return result
        time.sleep(0.8)
    if (result.get("power") or "").lower() != "on":
        raise YamahaError("Yamaha receiver did not power on") from last_error
    raise YamahaError(f"Yamaha receiver stayed on {result.get('input')}")


def _four_stream_input_id(state: dict) -> str | None:
    for item in state.get("inputs") or []:
        if (item.get("name") or "").strip() == "4Stream":
            raw = item.get("id")
            if raw:
                return str(raw)
    return None


def prepare_for_house_streaming() -> dict:
    """Power on, select 4Stream, set 2ch Stereo for house UP2STREAM output."""
    current = status()
    if (current.get("power") or "").lower() != "on":
        current = set_power(True)

    stream_in = _four_stream_input_id(current)
    if stream_in and (current.get("input") or "").upper() != stream_in.upper():
        current = set_input(stream_in)

    canonical_2ch = SOUND_PROGRAMS["2ch stereo"]
    if (current.get("program") or "").lower() != canonical_2ch.lower():
        current = set_program("2ch stereo")

    return current
