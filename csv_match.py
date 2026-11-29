"""
Match CSV artist/title rows against the local library (no external APIs).
"""

from __future__ import annotations

import csv
import io
import re
from typing import Iterable

_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def normalize_name(text: str | None) -> str:
    """Lowercase, drop punctuation, map &/and, strip leading 'the ', collapse spaces."""
    s = (text or "").strip().lower()
    if not s:
        return ""
    s = s.replace("&", " and ")
    s = _PUNCT_RE.sub(" ", s)
    s = _SPACE_RE.sub(" ", s).strip()
    if s.startswith("the "):
        s = s[4:].strip()
    return s


def compact_name(text: str | None) -> str:
    """Normalized name with spaces removed (Man Eater ≈ Maneater)."""
    return normalize_name(text).replace(" ", "")


def _artist_tokens(norm: str) -> list[str]:
    """Tokens for artist compare; drop filler words like 'and'."""
    return [t for t in (norm or "").split() if t and t not in {"and", "feat", "ft", "with"}]


def _artist_compatible(q: str, lib: str) -> bool:
    """
    True when artists are the same or one is a shortened form of the other
    (e.g. Hall & Oates ≈ Daryl Hall & John Oates; McCoys ≈ The McCoys).
    """
    if not q or not lib:
        return False
    if q == lib:
        return True
    if q in lib or lib in q:
        return True
    qc, lc = q.replace(" ", ""), lib.replace(" ", "")
    if qc == lc or qc in lc or lc in qc:
        return True
    qt, lt = _artist_tokens(q), _artist_tokens(lib)
    if not qt or not lt:
        return False
    shorter, longer = (qt, lt) if len(qt) <= len(lt) else (lt, qt)
    longer_set = set(longer)
    return all(t in longer_set for t in shorter)


def _title_score(q_norm: str, q_compact: str, lib_norm: str, lib_compact: str) -> int | None:
    """Higher is better; None = no title match."""
    if not q_norm or not lib_norm:
        return None
    if q_norm == lib_norm:
        return 100
    if q_compact and q_compact == lib_compact:
        return 90
    if q_norm in lib_norm or lib_norm in q_norm:
        return 70
    if q_compact and lib_compact and (q_compact in lib_compact or lib_compact in q_compact):
        return 60
    return None


def find_best_match(query_artist: str, query_title: str, songs: list[dict]) -> dict | None:
    """Return best library song dict for a query, or None."""
    qa = normalize_name(query_artist)
    qt = normalize_name(query_title)
    if not qa or not qt:
        return None
    qt_c = compact_name(query_title)

    best: dict | None = None
    best_score = -1

    for song in songs:
        la = normalize_name(song.get("artist"))
        if not _artist_compatible(qa, la):
            continue
        lt = normalize_name(song.get("title"))
        lt_c = compact_name(song.get("title"))
        tscore = _title_score(qt, qt_c, lt, lt_c)
        if tscore is None:
            continue
        # Prefer closer artist names when title scores tie
        if qa == la:
            ascore = 20
        elif qa in la or la in qa:
            ascore = 10
        else:
            ascore = 5
        score = tscore + ascore
        if score > best_score:
            best_score = score
            best = song

    return best


def parse_query_rows(text: str) -> list[dict]:
    """
    Parse CSV text into [{artist, title}, ...].
    Accepts headers artist + song_title|title.
    """
    sample = text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(sample))
    if not reader.fieldnames:
        raise ValueError("CSV has no header row")

    fields = {((f or "").strip().lower()): f for f in reader.fieldnames if f}
    artist_key = fields.get("artist")
    title_key = fields.get("song_title") or fields.get("title") or fields.get("song")
    if not artist_key or not title_key:
        raise ValueError("CSV must include artist and song_title (or title) columns")

    rows = []
    for row in reader:
        artist = (row.get(artist_key) or "").strip()
        title = (row.get(title_key) or "").strip()
        if not artist and not title:
            continue
        rows.append({"artist": artist, "title": title})
    return rows


def match_csv_rows(rows: Iterable[dict], songs: list[dict]) -> list[dict]:
    """
    Match query rows to library songs.
    Returns list of match dicts (query + library fields); unmatched omitted.
    """
    out = []
    for row in rows:
        q_artist = row.get("artist") or ""
        q_title = row.get("title") or ""
        song = find_best_match(q_artist, q_title, songs)
        if not song:
            continue
        out.append(
            {
                "query_artist": q_artist,
                "query_title": q_title,
                "artist": song.get("artist") or "",
                "title": song.get("title") or "",
                "year": song.get("year") if song.get("year") is not None else "",
                "genre": song.get("genre") or "",
                "track_num": song.get("track_num") if song.get("track_num") is not None else "",
                "filename": song.get("filename") or "",
                "confidence": song.get("confidence") or "",
                "id": song.get("id") or "",
            }
        )
    return out


MATCH_CSV_COLUMNS = [
    "query_artist",
    "query_title",
    "artist",
    "title",
    "year",
    "genre",
    "track_num",
    "filename",
    "confidence",
    "id",
]


def matches_to_csv(matches: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=MATCH_CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for m in matches:
        writer.writerow(m)
    return buf.getvalue()
