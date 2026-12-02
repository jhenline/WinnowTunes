"""Normalized SQLite catalog for the music library.

The audio files remain the source of truth. This database is a fresh index:
artists, albums, genres, and tracks. It is not loaded from the old JSON index.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from datetime import datetime, timezone

from csv_match import normalize_name
from music_lib import (
    MUSIC_DIR,
    ROOT,
    cache_key,
    collection_name,
    get_songs,
    load_meta,
    parse_track_number,
    parse_year,
    read_tags,
    save_meta,
    shelf_label,
    song_id_for_path,
    utc_now_iso,
)

DB_FILE = os.path.join(ROOT, "catalog.sqlite")
ABOUT_PROMPT_EPOCH = 2
_ABOUT_PROMPT_EPOCH_FILE = os.path.join(ROOT, "cache", "about_prompt_epoch")
VALID_RATINGS = frozenset({"dislike", "like", "love"})
RATING_FILTERS = frozenset({"love", "like", "liked_loved", "unrated", "disliked"})
_lock = threading.Lock()
_GENRE_SPLIT = re.compile(r"\s*[;,]\s*")

_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS artists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS genres (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    title_key TEXT NOT NULL,
    album_artist_id INTEGER REFERENCES artists(id),
    credit TEXT,
    UNIQUE (album_artist_id, title_key)
);

CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    artist_id INTEGER REFERENCES artists(id),
    album_id INTEGER REFERENCES albums(id),
    disc INTEGER,
    track_num INTEGER,
    year INTEGER,
    duration_secs REAL,
    format TEXT,
    bitrate_kbps INTEGER,
    mtime_ns INTEGER,
    size INTEGER,
    verified INTEGER NOT NULL DEFAULT 0,
    about_song TEXT,
    about_artist TEXT,
    about_confidence TEXT,
    about_at TEXT
);

CREATE TABLE IF NOT EXISTS track_genres (
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    genre_id INTEGER NOT NULL REFERENCES genres(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (track_id, genre_id)
);

CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist_id);
CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS idx_albums_artist ON albums(album_artist_id);

CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY,
    track_id TEXT NOT NULL,
    played_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_plays_track ON plays(track_id);

CREATE TABLE IF NOT EXISTS to_buy (
    id INTEGER PRIMARY KEY,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    station TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL,
    UNIQUE (artist_key, title_key)
);
"""


def name_key(value: str) -> str:
    return " ".join((value or "").casefold().split())


def _like_contains(value: str) -> str:
    """Substring LIKE pattern. % and _ in the query stay literal."""
    text = " ".join((value or "").split())
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def split_genres(value: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for part in _GENRE_SPLIT.split(value or ""):
        name = " ".join(part.split())
        if not name:
            continue
        key = name_key(name)
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript(_SCHEMA)
    columns = {row["name"] for row in con.execute("PRAGMA table_info(albums)")}
    if "credit" not in columns:
        con.execute("ALTER TABLE albums ADD COLUMN credit TEXT")
    if "cover" not in columns:
        con.execute("ALTER TABLE albums ADD COLUMN cover TEXT")
    track_columns = {row["name"] for row in con.execute("PRAGMA table_info(tracks)")}
    if "verified" not in track_columns:
        con.execute("ALTER TABLE tracks ADD COLUMN verified INTEGER NOT NULL DEFAULT 0")
        _backfill_verified(con)
    for column in ("about_song", "about_artist", "about_confidence", "about_at"):
        if column not in track_columns:
            con.execute(f"ALTER TABLE tracks ADD COLUMN {column} TEXT")
    if "rating" not in track_columns:
        con.execute(
            "ALTER TABLE tracks ADD COLUMN rating TEXT "
            "CHECK (rating IS NULL OR rating IN ('dislike', 'like', 'love'))"
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_tracks_rating "
            "ON tracks(rating) WHERE rating IS NOT NULL"
        )
    _maybe_invalidate_about_cache(con)


def normalize_rating(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text not in VALID_RATINGS:
        raise ValueError(f"rating must be one of {', '.join(sorted(VALID_RATINGS))} or cleared")
    return text


def _rating_filter_clause(rating: str | None, *, exclude_disliked: bool = False) -> tuple[str, list]:
    """Return SQL fragment and params for rating browse / playback exclusion."""
    parts: list[str] = []
    params: list = []
    key = (rating or "").strip().lower()
    if key in RATING_FILTERS:
        if key == "liked_loved":
            parts.append("t.rating IN ('like', 'love')")
        elif key == "love":
            parts.append("t.rating = 'love'")
        elif key == "like":
            parts.append("t.rating = 'like'")
        elif key == "unrated":
            parts.append("t.rating IS NULL")
        elif key == "disliked":
            parts.append("t.rating = 'dislike'")
    if exclude_disliked:
        parts.append("(t.rating IS NULL OR t.rating != 'dislike')")
    if not parts:
        return "", []
    return " AND ".join(parts), params


def get_track_rating_by_path(path: str) -> str | None:
    abs_path = os.path.abspath(path)
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute(
                "SELECT rating FROM tracks WHERE path = ?",
                (abs_path,),
            ).fetchone()
            if not row:
                return None
            return normalize_rating(row["rating"])
        except ValueError:
            return None
        finally:
            con.close()


def set_track_rating(track_ref: str, rating: str | None) -> bool:
    """Set or clear rating by track id or absolute path. Missing row is left alone."""
    normalized = normalize_rating(rating)
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            by_path = os.path.isabs(track_ref) or os.path.sep in track_ref
            if by_path:
                abs_path = os.path.abspath(track_ref)
                cur = con.execute(
                    "UPDATE tracks SET rating = ? WHERE path = ?",
                    (normalized, abs_path),
                )
            else:
                cur = con.execute(
                    "UPDATE tracks SET rating = ? WHERE id = ?",
                    (normalized, track_ref.strip()),
                )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()


def song_matches_rating_filter(song_rating: str | None, rating_filter: str | None) -> bool:
    """Filter in-memory song dicts the same way as _rating_filter_clause."""
    key = (rating_filter or "").strip().lower()
    r = song_rating or None
    if key == "liked_loved":
        return r in ("like", "love")
    if key == "love":
        return r == "love"
    if key == "like":
        return r == "like"
    if key == "unrated":
        return r is None
    if key == "disliked":
        return r == "dislike"
    return True


def song_excluded_for_playback(song_rating: str | None, *, exclude_disliked: bool) -> bool:
    if not exclude_disliked:
        return False
    return (song_rating or None) == "dislike"


def _maybe_invalidate_about_cache(con: sqlite3.Connection) -> None:
    """Clear stored about-notes once when ABOUT_PROMPT_EPOCH changes."""
    os.makedirs(os.path.dirname(_ABOUT_PROMPT_EPOCH_FILE), exist_ok=True)
    current = ""
    if os.path.isfile(_ABOUT_PROMPT_EPOCH_FILE):
        with open(_ABOUT_PROMPT_EPOCH_FILE, encoding="utf-8") as f:
            current = (f.read() or "").strip()
    epoch = str(ABOUT_PROMPT_EPOCH)
    if current == epoch:
        return
    con.execute(
        """
        UPDATE tracks
        SET about_song = NULL, about_artist = NULL, about_confidence = NULL, about_at = NULL
        """
    )
    con.commit()
    with open(_ABOUT_PROMPT_EPOCH_FILE, "w", encoding="utf-8") as f:
        f.write(epoch)


def _backfill_verified(con: sqlite3.Connection) -> None:
    """Copy verified flags from songs_meta onto tracks with the same artist and title."""
    meta = load_meta()
    keys: set[str] = set()
    for key, entry in meta.items():
        if not isinstance(entry, dict) or not entry.get("verified"):
            continue
        keys.add(str(key))
        artist = entry.get("artist") or ""
        title = entry.get("title") or ""
        if artist or title:
            keys.add(cache_key(str(artist), str(title)))
    if not keys:
        return
    rows = con.execute(
        """
        SELECT t.id, t.verified, COALESCE(a.name, '') AS artist, COALESCE(t.title, '') AS title
        FROM tracks t
        LEFT JOIN artists a ON a.id = t.artist_id
        """
    ).fetchall()
    ids = [
        row["id"]
        for row in rows
        if not row["verified"] and cache_key(row["artist"], row["title"]) in keys
    ]
    if ids:
        con.executemany("UPDATE tracks SET verified = 1 WHERE id = ?", [(track_id,) for track_id in ids])


def set_track_verified(path: str, verified: bool) -> bool:
    """Set the verified flag on one catalog row. A missing row is left alone."""
    abs_path = os.path.abspath(path)
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            cur = con.execute(
                "UPDATE tracks SET verified = ? WHERE path = ?",
                (1 if verified else 0, abs_path),
            )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()


def _about_note(row: sqlite3.Row) -> dict:
    confidence = row["about_confidence"] or "low"
    if confidence not in ("high", "medium", "low"):
        confidence = "low"
    return {
        "song": (row["about_song"] or "").strip(),
        "artist": (row["about_artist"] or "").strip(),
        "confidence": confidence,
    }


def load_track_about(track_id: str) -> dict | None:
    """Return a stored about-note for this track.

    A note already saved for another file of the same artist and title is copied
    onto this track so that file does not need its own API call.
    """
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute(
                """
                SELECT t.about_song, t.about_artist, t.about_confidence, t.about_at,
                       COALESCE(a.name, '') AS artist, COALESCE(t.title, '') AS title
                FROM tracks t
                LEFT JOIN artists a ON a.id = t.artist_id
                WHERE t.id = ?
                """,
                (track_id,),
            ).fetchone()
            if not row:
                return None
            if row["about_at"]:
                return _about_note(row)
            artist_key = name_key(row["artist"])
            title_key = name_key(row["title"])
            if not artist_key or not title_key:
                return None
            others = con.execute(
                """
                SELECT t.about_song, t.about_artist, t.about_confidence,
                       COALESCE(a.name, '') AS artist, COALESCE(t.title, '') AS title
                FROM tracks t
                LEFT JOIN artists a ON a.id = t.artist_id
                WHERE t.id != ? AND t.about_at IS NOT NULL
                """,
                (track_id,),
            ).fetchall()
            for other in others:
                if name_key(other["artist"]) != artist_key or name_key(other["title"]) != title_key:
                    continue
                note = _about_note(other)
                con.execute(
                    """
                    UPDATE tracks
                    SET about_song = ?, about_artist = ?, about_confidence = ?, about_at = ?
                    WHERE id = ?
                    """,
                    (note["song"], note["artist"], note["confidence"], utc_now_iso(), track_id),
                )
                con.commit()
                return note
            return None
        finally:
            con.close()


def save_track_about(track_id: str, song: str, artist: str, confidence: str) -> bool:
    """Store a successful about-note. A missing track is left alone."""
    if confidence not in ("high", "medium", "low"):
        confidence = "low"
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            cur = con.execute(
                """
                UPDATE tracks
                SET about_song = ?, about_artist = ?, about_confidence = ?, about_at = ?
                WHERE id = ?
                """,
                ((song or "").strip(), (artist or "").strip(), confidence, utc_now_iso(), track_id),
            )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()


def mark_paths_verified(paths: list[str]) -> int:
    """Mark catalog tracks that have a year as verified, and mirror that into songs_meta.

    Tracks with no year are left unverified. Returns how many tracks were marked.
    """
    abs_paths = [os.path.abspath(path) for path in paths if path]
    if not abs_paths:
        return 0
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            found = []
            for path in abs_paths:
                row = con.execute(
                    """
                    SELECT t.path, t.year, COALESCE(a.name, '') AS artist, COALESCE(t.title, '') AS title
                    FROM tracks t
                    LEFT JOIN artists a ON a.id = t.artist_id
                    WHERE t.path = ?
                    """,
                    (path,),
                ).fetchone()
                if row and row["year"] is not None:
                    found.append(row)
            if not found:
                return 0
            con.executemany(
                "UPDATE tracks SET verified = 1 WHERE path = ?",
                [(row["path"],) for row in found],
            )
            con.commit()
        finally:
            con.close()
    meta = load_meta()
    now = utc_now_iso()
    for row in found:
        key = cache_key(row["artist"], row["title"])
        entry = dict(meta.get(key) or {})
        entry.update(
            {
                "artist": row["artist"],
                "title": row["title"],
                "year": row["year"],
                "verified": True,
                "confidence": "verified",
                "source": "user",
                "updated_at": now,
            }
        )
        entry.setdefault("notes", "")
        entry.setdefault("candidates", [])
        meta[key] = entry
    save_meta(meta)
    return len(found)


def _artist_id(con: sqlite3.Connection, name: str | None) -> int | None:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        return None
    key = name_key(cleaned)
    row = con.execute("SELECT id, name FROM artists WHERE name_key = ?", (key,)).fetchone()
    if row:
        return int(row["id"])
    cur = con.execute("INSERT INTO artists (name, name_key) VALUES (?, ?)", (cleaned, key))
    return int(cur.lastrowid)


def _genre_id(con: sqlite3.Connection, name: str) -> int:
    key = name_key(name)
    row = con.execute("SELECT id FROM genres WHERE name_key = ?", (key,)).fetchone()
    if row:
        return int(row["id"])
    cur = con.execute("INSERT INTO genres (name, name_key) VALUES (?, ?)", (name, key))
    return int(cur.lastrowid)


def _album_id(
    con: sqlite3.Connection,
    title: str | None,
    album_artist_id: int | None,
    credit: str | None = None,
    *,
    set_credit: bool = False,
) -> int | None:
    cleaned = " ".join((title or "").split())
    if not cleaned:
        return None
    key = name_key(cleaned)
    row = con.execute(
        "SELECT id FROM albums WHERE album_artist_id IS ? AND title_key = ?",
        (album_artist_id, key),
    ).fetchone()
    if row:
        album_id = int(row["id"])
        if set_credit:
            con.execute("UPDATE albums SET credit = ? WHERE id = ?", (credit, album_id))
        return album_id
    cur = con.execute(
        "INSERT INTO albums (title, title_key, album_artist_id, credit) VALUES (?, ?, ?, ?)",
        (cleaned, key, album_artist_id, credit if set_credit else None),
    )
    return int(cur.lastrowid)


def _upsert_track(con: sqlite3.Connection, path: str, tags: dict, mtime_ns: int, size: int) -> None:
    artist_id = _artist_id(con, tags.get("artist"))
    shelf = (tags.get("collection") or "").strip()
    credit = (tags.get("albumartist") or "").strip()
    if tags.get("album") and shelf:
        album_artist_id = _artist_id(con, shelf_label(shelf))
        album_id = _album_id(con, tags.get("album"), album_artist_id, credit, set_credit=True)
    else:
        album_artist_id = _artist_id(con, credit) if tags.get("album") and credit else None
        album_id = _album_id(con, tags.get("album"), album_artist_id)
    track_id = song_id_for_path(path)
    year = parse_year(tags.get("originalyear")) or parse_year(tags.get("date"))
    con.execute(
        """
        INSERT INTO tracks (
            id, path, title, artist_id, album_id, disc, track_num, year,
            duration_secs, format, bitrate_kbps, mtime_ns, size
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
            id = excluded.id,
            title = excluded.title,
            artist_id = excluded.artist_id,
            album_id = excluded.album_id,
            disc = excluded.disc,
            track_num = excluded.track_num,
            year = excluded.year,
            duration_secs = excluded.duration_secs,
            format = excluded.format,
            bitrate_kbps = excluded.bitrate_kbps,
            mtime_ns = excluded.mtime_ns,
            size = excluded.size
        """,
        (
            track_id,
            path,
            (tags.get("title") or os.path.splitext(os.path.basename(path))[0]).strip() or "Untitled",
            artist_id,
            album_id,
            parse_track_number(tags.get("discnumber")),
            parse_track_number(tags.get("tracknumber")),
            year,
            tags.get("duration_secs"),
            tags.get("format"),
            tags.get("bitrate_kbps"),
            mtime_ns,
            size,
        ),
    )
    con.execute("DELETE FROM track_genres WHERE track_id = ?", (track_id,))
    for position, name in enumerate(split_genres(tags.get("genre") or "")):
        con.execute(
            "INSERT OR IGNORE INTO track_genres (track_id, genre_id, position) VALUES (?, ?, ?)",
            (track_id, _genre_id(con, name), position),
        )


def _delete_orphans(con: sqlite3.Connection) -> None:
    con.execute(
        """
        DELETE FROM albums
        WHERE id NOT IN (SELECT album_id FROM tracks WHERE album_id IS NOT NULL)
        """
    )
    con.execute(
        """
        DELETE FROM artists
        WHERE id NOT IN (
            SELECT artist_id FROM tracks WHERE artist_id IS NOT NULL
            UNION
            SELECT album_artist_id FROM albums WHERE album_artist_id IS NOT NULL
        )
        """
    )
    con.execute(
        """
        DELETE FROM genres
        WHERE id NOT IN (SELECT genre_id FROM track_genres)
        """
    )


def sync_catalog(*, force: bool = False) -> None:
    """Index files under music/ and drop rows whose files are gone."""
    if not os.path.isdir(MUSIC_DIR):
        os.makedirs(MUSIC_DIR, exist_ok=True)
    paths = [os.path.abspath(path) for path in get_songs()]
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            existing = {
                row["path"]: (row["mtime_ns"], row["size"], row["album_artist"])
                for row in con.execute(
                    """
                    SELECT t.path, t.mtime_ns, t.size, aa.name AS album_artist
                    FROM tracks t
                    LEFT JOIN albums al ON al.id = t.album_id
                    LEFT JOIN artists aa ON aa.id = al.album_artist_id
                    """
                )
            }
            present = set(paths)
            con.execute("BEGIN")
            for path in paths:
                st = os.stat(path)
                prev = existing.get(path)
                shelf = collection_name(path)
                expected = shelf_label(shelf) if shelf else None
                if (
                    not force
                    and prev is not None
                    and prev[0] == st.st_mtime_ns
                    and prev[1] == st.st_size
                    and (not shelf or prev[2] == expected)
                ):
                    continue
                _upsert_track(con, path, read_tags(path), st.st_mtime_ns, st.st_size)
            for path in existing:
                if path not in present:
                    con.execute("DELETE FROM tracks WHERE path = ?", (path,))
            _delete_orphans(con)
            _backfill_verified(con)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()


def album_for_track_path(path: str) -> dict | None:
    """Album id, title, and album artist currently indexed for a file."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute(
                """
                SELECT al.id AS album_id, al.title AS album,
                       aa.id AS album_artist_id, aa.name AS album_artist
                FROM tracks t
                LEFT JOIN albums al ON al.id = t.album_id
                LEFT JOIN artists aa ON aa.id = al.album_artist_id
                WHERE t.path = ?
                """,
                (os.path.abspath(path),),
            ).fetchone()
            if not row or row["album_id"] is None:
                return None
            return {
                "id": int(row["album_id"]),
                "title": row["album"] or "",
                "artist_id": row["album_artist_id"],
                "artist": row["album_artist"] or "",
            }
        finally:
            con.close()


def path_for_id(song_id: str) -> str | None:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute("SELECT path FROM tracks WHERE id = ?", (song_id,)).fetchone()
            return row["path"] if row else None
        finally:
            con.close()


def library_counts() -> dict:
    """Artist, album, track, and verified totals."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            artists = con.execute(
                """
                SELECT COUNT(*) AS n FROM artists a
                WHERE EXISTS (SELECT 1 FROM albums al WHERE al.album_artist_id = a.id)
                   OR EXISTS (
                        SELECT 1 FROM tracks t
                        WHERE t.artist_id = a.id AND t.album_id IS NULL
                   )
                """
            ).fetchone()["n"]
            albums = con.execute("SELECT COUNT(*) AS n FROM albums").fetchone()["n"]
            tracks = con.execute("SELECT COUNT(*) AS n FROM tracks").fetchone()["n"]
            verified = con.execute(
                "SELECT COUNT(*) AS n FROM tracks WHERE verified = 1"
            ).fetchone()["n"]
            return {
                "artists": int(artists),
                "albums": int(albums),
                "tracks": int(tracks),
                "verified": int(verified),
            }
        finally:
            con.close()


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _user_tables(con: sqlite3.Connection) -> list[str]:
    return [
        row["name"]
        for row in con.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        )
    ]


def _json_value(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def list_catalog_tables() -> list[dict]:
    """User tables in the catalog, with a row count for each."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            tables = []
            for name in _user_tables(con):
                quoted = _quote_ident(name)
                n = con.execute(f"SELECT COUNT(*) AS n FROM {quoted}").fetchone()["n"]
                tables.append({"name": name, "rows": int(n)})
            return tables
        finally:
            con.close()


def catalog_table_page(
    name: str, offset: int = 0, limit: int = 50, q: str | None = None
) -> dict | None:
    """One page of rows from a catalog table. None when the name is not a user table."""
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), 200))
    query = (q or "").strip()
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            if name not in set(_user_tables(con)):
                return None
            quoted = _quote_ident(name)
            columns = [
                row["name"] for row in con.execute(f"PRAGMA table_info({quoted})")
            ]
            where = ""
            filter_params: list = []
            if query and columns:
                like = f"%{query}%"
                predicates = " OR ".join(
                    f"CAST({_quote_ident(col)} AS TEXT) LIKE ?" for col in columns
                )
                where = f" WHERE ({predicates})"
                filter_params = [like] * len(columns)
            total = int(
                con.execute(
                    f"SELECT COUNT(*) AS n FROM {quoted}{where}", filter_params
                ).fetchone()["n"]
            )
            rows = con.execute(
                f"SELECT * FROM {quoted}{where} ORDER BY rowid LIMIT ? OFFSET ?",
                (*filter_params, limit, offset),
            ).fetchall()
            result = {
                "name": name,
                "columns": columns,
                "total": total,
                "offset": offset,
                "limit": limit,
                "rows": [
                    {key: _json_value(row[key]) for key in row.keys()}
                    for row in rows
                ],
            }
            if query:
                result["q"] = query
            return result
        finally:
            con.close()


def _played_at() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def record_play(track_id: str) -> bool:
    """Record one counted play for a track that is still in the catalog.

    Returns False when the id is missing. Plays are not tied with a foreign
    key, so a later rescan can drop the track without failing on this table.
    """
    track_id = (track_id or "").strip()
    if not track_id:
        return False
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone()
            if not row:
                return False
            con.execute(
                "INSERT INTO plays (track_id, played_at) VALUES (?, ?)",
                (track_id, _played_at()),
            )
            con.commit()
            return True
        finally:
            con.close()


def _buy_item(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "artist": row["artist"] or "",
        "title": row["title"] or "",
        "station": row["station"] or "",
        "added_at": row["added_at"] or "",
    }


def list_to_buy() -> list[dict]:
    """Songs heard on the radio and missing from the library, newest first."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute("SELECT * FROM to_buy ORDER BY id DESC").fetchall()
            return [_buy_item(row) for row in rows]
        finally:
            con.close()


def add_to_buy(artist: str, title: str, station: str = "") -> tuple[dict, bool]:
    """Insert a miss. Returns the row and whether this call created it."""
    artist = " ".join((artist or "").split())
    title = " ".join((title or "").split())
    station = " ".join((station or "").split())[:120]
    artist_key = normalize_name(artist)
    title_key = normalize_name(title)
    if not artist_key or not title_key:
        raise ValueError("Artist and title are required")
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            existing = con.execute(
                "SELECT * FROM to_buy WHERE artist_key = ? AND title_key = ?",
                (artist_key, title_key),
            ).fetchone()
            if existing:
                return _buy_item(existing), False
            try:
                cur = con.execute(
                    """
                    INSERT INTO to_buy (artist, title, artist_key, title_key, station, added_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (artist[:200], title[:200], artist_key, title_key, station, _played_at()),
                )
            except sqlite3.IntegrityError:
                existing = con.execute(
                    "SELECT * FROM to_buy WHERE artist_key = ? AND title_key = ?",
                    (artist_key, title_key),
                ).fetchone()
                return _buy_item(existing), False
            con.commit()
            row = con.execute("SELECT * FROM to_buy WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _buy_item(row), True
        finally:
            con.close()


def remove_to_buy(item_id: int) -> bool:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            cur = con.execute("DELETE FROM to_buy WHERE id = ?", (int(item_id),))
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()


def _rank_limit(limit: int) -> int:
    return max(1, min(int(limit), 100))


def top_tracks(limit: int = 20) -> list[dict]:
    """Tracks ordered by play count."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute(
                """
                SELECT t.id,
                       t.title,
                       COALESCE(a.name, '') AS artist,
                       COUNT(*) AS plays
                FROM plays p
                JOIN tracks t ON t.id = p.track_id
                LEFT JOIN artists a ON a.id = t.artist_id
                GROUP BY t.id
                ORDER BY plays DESC, t.title COLLATE NOCASE, t.id
                LIMIT ?
                """,
                (_rank_limit(limit),),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "artist": row["artist"],
                    "plays": int(row["plays"]),
                }
                for row in rows
            ]
        finally:
            con.close()


def recent_plays(limit: int = 20) -> list[dict]:
    """Individual play events, newest first."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute(
                """
                SELECT t.id,
                       t.title,
                       COALESCE(a.name, '') AS artist,
                       p.played_at
                FROM plays p
                JOIN tracks t ON t.id = p.track_id
                LEFT JOIN artists a ON a.id = t.artist_id
                ORDER BY p.played_at DESC, p.id DESC
                LIMIT ?
                """,
                (_rank_limit(limit),),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "artist": row["artist"],
                    "played_at": row["played_at"] or "",
                }
                for row in rows
            ]
        finally:
            con.close()


def top_artists(limit: int = 20) -> list[dict]:
    """Artists ordered by plays of their current tracks."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute(
                """
                SELECT a.id, a.name, COUNT(*) AS plays
                FROM plays p
                JOIN tracks t ON t.id = p.track_id
                JOIN artists a ON a.id = t.artist_id
                GROUP BY a.id
                ORDER BY plays DESC, a.name COLLATE NOCASE, a.id
                LIMIT ?
                """,
                (_rank_limit(limit),),
            ).fetchall()
            return [
                {"id": int(row["id"]), "name": row["name"], "plays": int(row["plays"])}
                for row in rows
            ]
        finally:
            con.close()


def track_count() -> int:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            row = con.execute("SELECT COUNT(*) AS n FROM tracks").fetchone()
            return int(row["n"])
        finally:
            con.close()


def list_artists(*, unverified_only: bool = False, q: str | None = None) -> list[dict]:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            sql = """
                SELECT a.id, a.name,
                    (SELECT COUNT(*) FROM albums al WHERE al.album_artist_id = a.id) AS album_count,
                    (
                        SELECT COUNT(*) FROM tracks t
                        LEFT JOIN albums al ON al.id = t.album_id
                        WHERE t.artist_id = a.id OR al.album_artist_id = a.id
                    ) AS track_count,
                    (
                        SELECT COUNT(*) FROM tracks t
                        LEFT JOIN albums al ON al.id = t.album_id
                        WHERE t.verified = 0
                          AND (
                            al.album_artist_id = a.id
                            OR (t.album_id IS NULL AND t.artist_id = a.id)
                          )
                    ) AS unverified_count
                FROM artists a
                WHERE (
                    EXISTS (SELECT 1 FROM albums al WHERE al.album_artist_id = a.id)
                    OR EXISTS (
                        SELECT 1 FROM tracks t
                        WHERE t.artist_id = a.id AND t.album_id IS NULL
                    )
                )
            """
            params: list = []
            if unverified_only:
                sql += """
                   AND EXISTS (
                        SELECT 1 FROM tracks t
                        LEFT JOIN albums al ON al.id = t.album_id
                        WHERE t.verified = 0
                          AND (
                            al.album_artist_id = a.id
                            OR (t.album_id IS NULL AND t.artist_id = a.id)
                          )
                   )
                """
            query = " ".join((q or "").split())
            if query:
                like = _like_contains(query)
                sql += " AND a.name LIKE ? ESCAPE '\\'"
                params.append(like)
            sql += " ORDER BY a.name_key"
            rows = con.execute(sql, params).fetchall()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "album_count": row["album_count"],
                    "track_count": row["track_count"],
                    "unverified_count": row["unverified_count"],
                }
                for row in rows
            ]
        finally:
            con.close()


def list_albums(
    artist_id: int | None = None,
    *,
    unverified_only: bool = False,
    q: str | None = None,
) -> list[dict]:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            sql = """
                SELECT al.id, al.title, al.album_artist_id, al.cover, a.name AS artist,
                    (SELECT COUNT(*) FROM tracks t WHERE t.album_id = al.id) AS track_count,
                    (SELECT COUNT(*) FROM tracks t WHERE t.album_id = al.id AND t.verified = 0) AS unverified_count
                FROM albums al
                LEFT JOIN artists a ON a.id = al.album_artist_id
            """
            clauses: list[str] = []
            params: list = []
            if artist_id is not None:
                clauses.append("al.album_artist_id = ?")
                params.append(artist_id)
            if unverified_only:
                clauses.append(
                    "EXISTS (SELECT 1 FROM tracks t WHERE t.album_id = al.id AND t.verified = 0)"
                )
            query = " ".join((q or "").split())
            if query:
                like = _like_contains(query)
                clauses.append(
                    "(a.name LIKE ? ESCAPE '\\' OR al.title LIKE ? ESCAPE '\\')"
                )
                params.extend([like, like])
            if clauses:
                sql += " WHERE " + " AND ".join(clauses)
            sql += " ORDER BY a.name_key, al.title_key"
            rows = con.execute(sql, params).fetchall()
            return [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "artist_id": row["album_artist_id"],
                    "artist": row["artist"] or "",
                    "track_count": row["track_count"],
                    "unverified_count": row["unverified_count"],
                    "cover": row["cover"],
                }
                for row in rows
            ]
        finally:
            con.close()


def album_art_jobs(album_id: int | None = None, *, force: bool = False) -> list[dict]:
    """Albums that still need artwork, with the track paths to inspect.

    force includes albums already marked missing. Albums that already have
    art are left out unless a specific album id is requested.
    """
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            sql = """
                SELECT al.id, al.title, al.cover, aa.name AS artist, t.path
                FROM albums al
                LEFT JOIN artists aa ON aa.id = al.album_artist_id
                JOIN tracks t ON t.album_id = al.id
            """
            params: list = []
            where: list[str] = []
            if album_id is not None:
                where.append("al.id = ?")
                params.append(album_id)
            elif force:
                where.append("(al.cover IS NULL OR al.cover = 'missing')")
            else:
                where.append("al.cover IS NULL")
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY al.id, t.disc, t.track_num, t.title"
            rows = con.execute(sql, params).fetchall()
        finally:
            con.close()
    grouped: dict[int, dict] = {}
    for row in rows:
        item = grouped.get(row["id"])
        if item is None:
            item = {
                "id": row["id"],
                "title": row["title"] or "",
                "artist": row["artist"] or "",
                "cover": row["cover"],
                "paths": [],
            }
            grouped[row["id"]] = item
        item["paths"].append(row["path"])
    return list(grouped.values())


def set_album_cover(album_id: int, status: str | None) -> None:
    """Record present, missing, or not-yet-tried (NULL) for one album."""
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            con.execute("UPDATE albums SET cover = ? WHERE id = ?", (status, album_id))
            con.commit()
        finally:
            con.close()


def _genre_names(con: sqlite3.Connection) -> dict[str, str]:
    grouped: dict[str, list[tuple[int, str]]] = {}
    for row in con.execute(
        """
        SELECT tg.track_id, tg.position, g.name
        FROM track_genres tg
        JOIN genres g ON g.id = tg.genre_id
        ORDER BY tg.track_id, tg.position
        """
    ):
        grouped.setdefault(row["track_id"], []).append((row["position"], row["name"]))
    return {track_id: "; ".join(name for _pos, name in names) for track_id, names in grouped.items()}


def _row_tags(row: sqlite3.Row, genre: str) -> dict:
    return {
        "artist": row["artist"] or "",
        "title": row["title"] or "",
        "album": row["album"] or "",
        "albumartist": row["album_artist"] or "",
        "album_artist_credit": row["album_artist_credit"] or "",
        "collection": (row["album_artist"] or "") if row["album_artist_credit"] is not None else "",
        "discnumber": str(row["disc"]) if row["disc"] else None,
        "tracknumber": str(row["track_num"]) if row["track_num"] else None,
        "date": str(row["year"]) if row["year"] else None,
        "originalyear": str(row["year"]) if row["year"] else None,
        "genre": genre,
        "duration_secs": row["duration_secs"],
        "format": row["format"],
        "bitrate_kbps": row["bitrate_kbps"],
        "album_id": row["album_id"],
        "artist_id": row["artist_id"],
        "album_artist_id": row["album_artist_id"],
        "cover": row["cover"],
        "verified": bool(row["verified"]),
        "rating": normalize_rating(row["rating"]) if row["rating"] is not None else None,
    }


_TRACK_SQL = """
SELECT t.id, t.path, t.title, t.disc, t.track_num, t.year, t.duration_secs, t.format, t.bitrate_kbps,
       t.verified, t.rating, t.artist_id,
       ar.name AS artist, al.id AS album_id, al.title AS album, al.cover AS cover,
       al.album_artist_id, aa.name AS album_artist, al.credit AS album_artist_credit
FROM tracks t
LEFT JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
LEFT JOIN artists aa ON aa.id = al.album_artist_id
"""


def iter_track_tags() -> list[tuple[str, dict]]:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            genres = _genre_names(con)
            rows = con.execute(
                _TRACK_SQL + " ORDER BY aa.name_key, al.title_key, t.disc, t.track_num, t.title"
            ).fetchall()
            return [(row["path"], _row_tags(row, genres.get(row["id"], ""))) for row in rows]
        finally:
            con.close()


def query_track_tags(
    *,
    artist_id: int | None = None,
    album_id: int | None = None,
    artist_ids: list[int] | None = None,
    album_ids: list[int] | None = None,
    q: str | None = None,
    limit: int | None = None,
    rating: str | None = None,
    exclude_disliked: bool = False,
) -> list[tuple[str, dict]]:
    clauses: list[str] = []
    params: list = []
    album_id_list = [n for n in (album_ids or []) if n is not None]
    artist_id_list = [n for n in (artist_ids or []) if n is not None]
    if album_id_list:
        placeholders = ",".join("?" * len(album_id_list))
        clauses.append(f"t.album_id IN ({placeholders})")
        params.extend(album_id_list)
    elif album_id is not None:
        clauses.append("t.album_id = ?")
        params.append(album_id)
    elif artist_id_list:
        placeholders = ",".join("?" * len(artist_id_list))
        clauses.append(
            f"(t.artist_id IN ({placeholders}) OR al.album_artist_id IN ({placeholders}))"
        )
        params.extend(artist_id_list)
        params.extend(artist_id_list)
    elif artist_id is not None:
        clauses.append("(t.artist_id = ? OR al.album_artist_id = ?)")
        params.extend([artist_id, artist_id])
    if q:
        like = f"%{q.strip()}%"
        clauses.append(
            "(t.title LIKE ? OR ar.name LIKE ? OR al.title LIKE ? OR aa.name LIKE ? OR t.path LIKE ?)"
        )
        params.extend([like, like, like, like, like])
    rating_sql, rating_params = _rating_filter_clause(rating, exclude_disliked=exclude_disliked)
    if rating_sql:
        clauses.append(rating_sql)
        params.extend(rating_params)
    sql = _TRACK_SQL
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY aa.name_key, al.title_key, t.disc, t.track_num, t.title"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute(sql, params).fetchall()
            if not rows:
                return []
            genres = _genre_names(con)
            return [(row["path"], _row_tags(row, genres.get(row["id"], ""))) for row in rows]
        finally:
            con.close()
