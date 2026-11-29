#!/usr/bin/env python3
"""
Coda — local music library UI.

  .venv/bin/python webapp.py
  # or: .venv/bin/uvicorn webapp:app --reload --port 8765
"""

from __future__ import annotations

import mimetypes
import os
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from combined_lookup import run_combined_lookup
from csv_match import match_csv_rows, matches_to_csv, parse_query_rows
from genre_lookup import GenreLookup, fill_genre_for_path, is_suspicious_genre
from music_lib import (
    CONFIDENCE_ORDER,
    ROOT,
    apply_metadata_fix,
    apply_year_fix,
    find_duplicate_paths,
    get_library_summaries,
    get_songs,
    list_new_song_paths,
    load_meta,
    mark_paths_ingested,
    resolve_path_by_id,
    save_meta,
    seed_meta_for_songs,
    song_summary,
    utc_now_iso,
)
from openai_lookup import openai_configured
from year_lookup import MusicBrainzClient

load_dotenv(os.path.join(ROOT, ".env"))

STATIC_DIR = os.path.join(ROOT, "static")
TEMPLATES_DIR = os.path.join(ROOT, "templates")
ASSETS_DIR = os.path.join(ROOT, "assets")

app = FastAPI(title="Coda", docs_url="/api/docs")
templates = Jinja2Templates(directory=TEMPLATES_DIR)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if os.path.isdir(ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")

_mb = MusicBrainzClient()


class SongPatch(BaseModel):
    year: int | None = Field(default=None, ge=1900, le=2100)
    artist: str | None = None
    title: str | None = None
    verified: bool | None = None
    notes: str | None = None
    apply_suggested: bool | None = None


class LookupBody(BaseModel):
    force: bool = False


class BatchApplyBody(BaseModel):
    dry_run: bool = True
    min_confidence: Literal["high", "medium"] = "high"


def _public_song(s: dict) -> dict:
    """Drop absolute path from API responses."""
    out = {k: v for k, v in s.items() if k != "path"}
    return out


def _list_songs() -> list[dict]:
    seed_meta_for_songs()
    return get_library_summaries()


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"title": "Coda"})


@app.get("/api/songs")
def api_songs(
    q: str | None = None,
    confidence: str | None = Query(
        default=None,
        description="Comma list: verified,high,medium,low,missing or 'needs_review'",
    ),
    verified: bool | None = None,
    sort: str = Query(
        default="track",
        pattern="^(track|year|artist|title|confidence|genre|duration|format)$",
    ),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
):
    all_songs = _list_songs()
    songs = all_songs

    if q:
        ql = q.lower().strip()
        songs = [
            s
            for s in songs
            if ql in (s["artist"] or "").lower()
            or ql in (s["title"] or "").lower()
            or ql in (s["filename"] or "").lower()
            or ql in (s.get("genre") or "").lower()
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

    reverse = order == "desc"

    def sort_key(s: dict) -> Any:
        if sort == "year":
            return (s.get("year") is None, s.get("year") or 0, s["artist"].lower(), s["title"].lower())
        if sort == "artist":
            return (s["artist"].lower(), s["title"].lower())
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
        # track
        return (s.get("track_num") is None, s.get("track_num") or 0, s["filename"])

    songs.sort(key=sort_key, reverse=reverse)

    counts: dict[str, int] = {}
    verified_n = 0
    for s in all_songs:
        c = s.get("confidence") or "missing"
        counts[c] = counts.get(c, 0) + 1
        if s.get("verified"):
            verified_n += 1

    return {
        "total": len(songs),
        "counts": counts,
        "verified": verified_n,
        "songs": [_public_song(s) for s in songs],
    }


@app.get("/api/songs/{song_id}")
def api_song(song_id: str):
    path = resolve_path_by_id(song_id)
    if not path:
        raise HTTPException(404, "Song not found")
    seed_meta_for_songs([path])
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
        return _public_song(song_summary(path, meta=meta))

    # Year/name change (or apply suggested) writes tags + filename
    if body.year is not None or body.apply_suggested or names_changed:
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
def api_media(song_id: str):
    path = resolve_path_by_id(song_id)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "Song not found")
    mime, _ = mimetypes.guess_type(path)
    if not mime:
        ext = os.path.splitext(path)[1].lower()
        mime = "audio/flac" if ext == ".flac" else "audio/mpeg"
    return FileResponse(path, media_type=mime, filename=os.path.basename(path))


@app.get("/api/status")
def api_status():
    return {
        "openai_configured": openai_configured(),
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
        description="If true, run year lookup + genre fill on newly detected files",
    ),
):
    """
    Detect files in music/ not yet through Rescan/Ingest (separate from UI listing).
    With ingest=true (default), seed meta and run year + genre pipelines on those only.
    """
    new_paths = list_new_song_paths()
    duplicates = find_duplicate_paths(new_paths)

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

    # Seed meta for newcomers only, then index them for display
    seed_meta_for_songs(new_paths)
    get_library_summaries()

    year_looked_up = 0
    year_applied = 0
    genre_applied = 0
    new_songs_out: list[dict] = []
    finalized_paths: list[str] = []

    if ingest:
        lookup = GenreLookup(mb=_mb)
        for path in new_paths:
            if not os.path.isfile(path):
                continue
            path_after = path
            try:
                out = run_combined_lookup(path, mb=_mb, force=False)
            except Exception as e:
                new_songs_out.append(
                    {
                        "filename": os.path.basename(path),
                        "error": f"year_lookup:{e}",
                    }
                )
                finalized_paths.append(path)
                continue
            if not out.get("skipped"):
                year_looked_up += 1
            if out.get("applied"):
                year_applied += 1

            # Path may have changed after rename on auto-apply
            song = out.get("song") or {}
            path_after = song.get("path") or path
            if not os.path.isfile(path_after):
                sid = song.get("id")
                resolved = resolve_path_by_id(sid) if sid else None
                path_after = resolved or path_after

            try:
                gout = fill_genre_for_path(path_after, lookup=lookup, force=False)
            except Exception as e:
                new_songs_out.append(
                    {
                        "id": song.get("id"),
                        "artist": song.get("artist"),
                        "title": song.get("title"),
                        "filename": os.path.basename(path_after),
                        "year_applied": out.get("applied", False),
                        "error": f"genre:{e}",
                    }
                )
                finalized_paths.append(path_after)
                continue

            if gout.get("applied"):
                genre_applied += 1
            song = gout.get("song") or song
            path_after = song.get("path") or path_after
            finalized_paths.append(path_after)
            new_songs_out.append(
                {
                    "id": song.get("id"),
                    "artist": song.get("artist"),
                    "title": song.get("title"),
                    "year": song.get("year"),
                    "genre": song.get("genre") or "",
                    "confidence": song.get("confidence"),
                    "verified": bool(song.get("verified")),
                    "filename": song.get("filename") or os.path.basename(path_after),
                    "year_applied": out.get("applied", False),
                    "genre_applied": gout.get("applied", False),
                }
            )
        # Mark attempted paths ingested so listing alone won't leave them pending forever
        mark_paths_ingested(finalized_paths or new_paths)
    else:
        for path in new_paths:
            s = song_summary(path)
            new_songs_out.append(_public_song(s))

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
        "year_looked_up": year_looked_up,
        "year_applied": year_applied,
        "genre_applied": genre_applied,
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


@app.post("/api/match/csv")
async def api_match_csv(file: UploadFile = File(...)):
    """Upload artist/song_title CSV; download CSV of library matches only."""
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty file")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except UnicodeDecodeError as e:
            raise HTTPException(400, "Could not decode CSV as UTF-8 or Latin-1") from e

    try:
        rows = parse_query_rows(text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e

    if not rows:
        raise HTTPException(400, "CSV has no data rows")

    songs = _list_songs()
    matches = match_csv_rows(rows, songs)
    csv_body = matches_to_csv(matches)

    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="coda-matches.csv"',
            "X-Query-Count": str(len(rows)),
            "X-Match-Count": str(len(matches)),
        },
    )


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
