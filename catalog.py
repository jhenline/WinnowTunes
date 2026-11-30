"""Normalized SQLite catalog for the music library.

The audio files remain the source of truth. This database is a fresh index:
artists, albums, genres, and tracks. It is not loaded from the old JSON index.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading

from music_lib import MUSIC_DIR, ROOT, get_songs, parse_track_number, parse_year, read_tags, song_id_for_path

DB_FILE = os.path.join(ROOT, "catalog.sqlite")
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
    size INTEGER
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
"""


def name_key(value: str) -> str:
    return " ".join((value or "").casefold().split())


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


def _album_id(con: sqlite3.Connection, title: str | None, album_artist_id: int | None) -> int | None:
    cleaned = " ".join((title or "").split())
    if not cleaned:
        return None
    key = name_key(cleaned)
    row = con.execute(
        "SELECT id FROM albums WHERE album_artist_id IS ? AND title_key = ?",
        (album_artist_id, key),
    ).fetchone()
    if row:
        return int(row["id"])
    cur = con.execute(
        "INSERT INTO albums (title, title_key, album_artist_id) VALUES (?, ?, ?)",
        (cleaned, key, album_artist_id),
    )
    return int(cur.lastrowid)


def _upsert_track(con: sqlite3.Connection, path: str, tags: dict, mtime_ns: int, size: int) -> None:
    artist_id = _artist_id(con, tags.get("artist"))
    album_artist_id = _artist_id(con, tags.get("albumartist")) if tags.get("album") else None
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
                row["path"]: (row["mtime_ns"], row["size"])
                for row in con.execute("SELECT path, mtime_ns, size FROM tracks")
            }
            present = set(paths)
            con.execute("BEGIN")
            for path in paths:
                st = os.stat(path)
                prev = existing.get(path)
                if (
                    not force
                    and prev is not None
                    and prev[0] == st.st_mtime_ns
                    and prev[1] == st.st_size
                ):
                    continue
                _upsert_track(con, path, read_tags(path), st.st_mtime_ns, st.st_size)
            for path in existing:
                if path not in present:
                    con.execute("DELETE FROM tracks WHERE path = ?", (path,))
            _delete_orphans(con)
            con.commit()
        except Exception:
            con.rollback()
            raise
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


def library_facts() -> dict:
    """Artist, album, and track totals, plus artist, title, and year for each track."""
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
            rows = con.execute(
                """
                SELECT COALESCE(a.name, '') AS artist,
                       COALESCE(t.title, '') AS title,
                       t.year
                FROM tracks t
                LEFT JOIN artists a ON a.id = t.artist_id
                """
            ).fetchall()
            return {
                "artists": int(artists),
                "albums": int(albums),
                "tracks": len(rows),
                "rows": [(row["artist"], row["title"], row["year"]) for row in rows],
            }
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


def list_artists() -> list[dict]:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            rows = con.execute(
                """
                SELECT a.id, a.name,
                    (SELECT COUNT(*) FROM albums al WHERE al.album_artist_id = a.id) AS album_count,
                    (
                        SELECT COUNT(*) FROM tracks t
                        LEFT JOIN albums al ON al.id = t.album_id
                        WHERE t.artist_id = a.id OR al.album_artist_id = a.id
                    ) AS track_count
                FROM artists a
                WHERE EXISTS (SELECT 1 FROM albums al WHERE al.album_artist_id = a.id)
                   OR EXISTS (
                        SELECT 1 FROM tracks t
                        WHERE t.artist_id = a.id AND t.album_id IS NULL
                   )
                ORDER BY a.name_key
                """
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "album_count": row["album_count"],
                    "track_count": row["track_count"],
                }
                for row in rows
            ]
        finally:
            con.close()


def list_albums(artist_id: int | None = None) -> list[dict]:
    with _lock:
        con = connect()
        try:
            ensure_schema(con)
            sql = """
                SELECT al.id, al.title, al.album_artist_id, a.name AS artist,
                    (SELECT COUNT(*) FROM tracks t WHERE t.album_id = al.id) AS track_count
                FROM albums al
                LEFT JOIN artists a ON a.id = al.album_artist_id
            """
            params: tuple = ()
            if artist_id is not None:
                sql += " WHERE al.album_artist_id = ?"
                params = (artist_id,)
            sql += " ORDER BY a.name_key, al.title_key"
            rows = con.execute(sql, params).fetchall()
            return [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "artist_id": row["album_artist_id"],
                    "artist": row["artist"] or "",
                    "track_count": row["track_count"],
                }
                for row in rows
            ]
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
        "discnumber": str(row["disc"]) if row["disc"] else None,
        "tracknumber": str(row["track_num"]) if row["track_num"] else None,
        "date": str(row["year"]) if row["year"] else None,
        "originalyear": str(row["year"]) if row["year"] else None,
        "genre": genre,
        "duration_secs": row["duration_secs"],
        "format": row["format"],
        "bitrate_kbps": row["bitrate_kbps"],
    }


_TRACK_SQL = """
SELECT t.id, t.path, t.title, t.disc, t.track_num, t.year, t.duration_secs, t.format, t.bitrate_kbps,
       ar.name AS artist, al.title AS album, aa.name AS album_artist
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
    q: str | None = None,
    limit: int | None = None,
) -> list[tuple[str, dict]]:
    clauses: list[str] = []
    params: list = []
    if album_id is not None:
        clauses.append("t.album_id = ?")
        params.append(album_id)
    elif artist_id is not None:
        clauses.append("(t.artist_id = ? OR al.album_artist_id = ?)")
        params.extend([artist_id, artist_id])
    if q:
        like = f"%{q.strip()}%"
        clauses.append(
            "(t.title LIKE ? OR ar.name LIKE ? OR al.title LIKE ? OR aa.name LIKE ? OR t.path LIKE ?)"
        )
        params.extend([like, like, like, like, like])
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
