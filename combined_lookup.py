"""
Combine MusicBrainz + OpenAI lookups; optionally auto-apply high-confidence fixes.
"""

from __future__ import annotations

from music_lib import (
    apply_metadata_fix,
    cache_key,
    filename_year,
    load_meta,
    read_tags,
    save_meta,
    song_summary,
    tag_year_fallback,
    utc_now_iso,
)
from openai_lookup import lookup_openai, openai_configured
from year_lookup import MusicBrainzClient, lookup_year


def merge_lookups(mb: dict, ai: dict) -> dict:
    """
    Merge MB + OpenAI results into a single suggestion.
    Auto-apply only when both years agree (high).
    """
    mb_year = mb.get("year")
    ai_year = ai.get("year") if ai.get("ok") else None
    mb_ok = bool(mb.get("ok", True))  # cache hits are ok
    ai_ok = bool(ai.get("ok"))

    artist = ai.get("artist")
    title = ai.get("title")
    notes_parts = []
    if ai.get("notes"):
        notes_parts.append(ai["notes"])

    if mb_year is not None and ai_year is not None and mb_year == ai_year:
        return {
            "year": mb_year,
            "confidence": "high",
            "source": "mb+openai",
            "reason": "years_agree",
            "artist": artist,
            "title": title,
            "auto_apply": True,
            "mb_year": mb_year,
            "openai_year": ai_year,
            "candidates": mb.get("candidates") or [],
            "openai": {
                "artist": artist,
                "title": title,
                "year": ai_year,
                "confidence": ai.get("confidence"),
                "notes": ai.get("notes") or "",
            },
            "notes": "; ".join(notes_parts),
            "ok": True,
        }

    if mb_year is not None and ai_year is not None and mb_year != ai_year:
        ai_conf = ai.get("confidence") or "medium"
        # High-confidence OpenAI wins over MB reissue/compilation years
        if ai_conf == "high":
            return {
                "year": ai_year,
                "confidence": "high",
                "source": "openai",
                "reason": "openai_high_over_mb",
                "artist": artist,
                "title": title,
                "auto_apply": True,
                "mb_year": mb_year,
                "openai_year": ai_year,
                "candidates": mb.get("candidates") or [],
                "openai": {
                    "artist": artist,
                    "title": title,
                    "year": ai_year,
                    "confidence": ai_conf,
                    "notes": ai.get("notes") or "",
                },
                "notes": "; ".join(notes_parts + [f"MB suggested {mb_year}"]),
                "ok": True,
            }
        # Prefer OpenAI year as suggestion; do not auto-apply
        return {
            "year": ai_year,
            "confidence": "medium",
            "source": "openai",
            "reason": "years_disagree",
            "artist": artist,
            "title": title,
            "auto_apply": False,
            "mb_year": mb_year,
            "openai_year": ai_year,
            "candidates": mb.get("candidates") or [],
            "openai": {
                "artist": artist,
                "title": title,
                "year": ai_year,
                "confidence": ai_conf,
                "notes": ai.get("notes") or "",
            },
            "notes": "; ".join(notes_parts + [f"MB suggested {mb_year}"]),
            "ok": True,
        }

    if ai_year is not None and mb_year is None:
        conf = ai.get("confidence") or "medium"
        if conf == "high":
            conf = "medium"  # alone, don't treat as agreement-high
        return {
            "year": ai_year,
            "confidence": conf,
            "source": "openai",
            "reason": "openai_only",
            "artist": artist,
            "title": title,
            "auto_apply": False,
            "mb_year": None,
            "openai_year": ai_year,
            "candidates": mb.get("candidates") or [],
            "openai": {
                "artist": artist,
                "title": title,
                "year": ai_year,
                "confidence": ai.get("confidence"),
                "notes": ai.get("notes") or "",
            },
            "notes": "; ".join(notes_parts),
            "ok": True,
        }

    if mb_year is not None and ai_year is None:
        return {
            "year": mb_year,
            "confidence": mb.get("confidence") or "medium",
            "source": "mb",
            "reason": "mb_only" if ai_ok else (ai.get("reason") or "openai_unavailable"),
            "artist": artist,
            "title": title,
            "auto_apply": False,
            "mb_year": mb_year,
            "openai_year": None,
            "candidates": mb.get("candidates") or [],
            "openai": {
                "artist": artist,
                "title": title,
                "year": None,
                "confidence": ai.get("confidence"),
                "notes": ai.get("notes") or "",
                "ok": ai_ok,
                "reason": ai.get("reason"),
            }
            if ai_ok or ai.get("reason")
            else None,
            "notes": "; ".join(notes_parts),
            "ok": mb_ok,
        }

    # Neither has a year
    return {
        "year": None,
        "confidence": "missing",
        "source": "missing",
        "reason": "no_year",
        "artist": artist,
        "title": title,
        "auto_apply": False,
        "mb_year": None,
        "openai_year": None,
        "candidates": mb.get("candidates") or [],
        "openai": {
            "artist": artist,
            "title": title,
            "year": None,
            "confidence": ai.get("confidence"),
            "notes": ai.get("notes") or "",
        }
        if ai_ok
        else None,
        "notes": "; ".join(notes_parts),
        "ok": False,
    }


def persist_merged_meta(
    artist: str,
    title: str,
    merged: dict,
    *,
    overwrite_verified: bool = False,
) -> dict | None:
    key = cache_key(artist, title)
    meta = load_meta()
    entry = meta.get(key) or {}
    if entry.get("verified") and not overwrite_verified:
        return None

    meta[key] = {
        **entry,
        "artist": artist,
        "title": title,
        "year": merged.get("year"),
        "confidence": merged.get("confidence", "low"),
        "verified": False,
        "source": merged.get("source", "mb"),
        "candidates": merged.get("candidates") or [],
        "openai": merged.get("openai"),
        "notes": merged.get("notes") or entry.get("notes", ""),
        "updated_at": utc_now_iso(),
    }
    save_meta(meta)
    return meta[key]


def run_combined_lookup(
    path: str,
    *,
    mb: MusicBrainzClient,
    force: bool = False,
) -> dict:
    """
    Run MB + OpenAI, merge, persist meta; auto-apply when years agree.
    Returns {skipped, reason, lookup, song, applied}.
    """
    tags = read_tags(path)
    artist, title = tags["artist"], tags["title"]
    summary = song_summary(path)

    if summary.get("verified") and not force:
        return {
            "skipped": True,
            "reason": "verified",
            "lookup": None,
            "song": summary,
            "applied": False,
        }

    current_year = (
        summary.get("year")
        or tag_year_fallback(tags)
        or filename_year(path)
    )

    mb_result = lookup_year(
        artist,
        title,
        mb=mb,
        tags=tags,
        use_cache=not force,
        write_cache=True,
        force=force,
    )

    if openai_configured():
        ai_result = lookup_openai(artist, title, current_year=current_year)
    else:
        ai_result = {
            "artist": None,
            "title": None,
            "year": None,
            "confidence": "low",
            "notes": "",
            "ok": False,
            "reason": "missing_api_key",
        }

    merged = merge_lookups(mb_result, ai_result)

    applied = False
    song = summary

    if merged.get("auto_apply") and merged.get("year") is not None:
        new_artist = merged.get("artist") or artist
        new_title = merged.get("title") or title
        try:
            song = apply_metadata_fix(
                path,
                artist=new_artist,
                title=new_title,
                year=merged["year"],
                verified=True,
                source=merged.get("source") or "mb+openai",
                confidence="verified",
                notes=merged.get("notes") or "",
                candidates=merged.get("candidates") or [],
                openai=merged.get("openai"),
            )
            applied = True
        except OSError as e:
            persist_merged_meta(artist, title, merged, overwrite_verified=force)
            song = song_summary(path)
            return {
                "skipped": False,
                "reason": f"apply_failed:{e}",
                "lookup": merged,
                "song": song,
                "applied": False,
            }
    else:
        persist_merged_meta(artist, title, merged, overwrite_verified=force)
        song = song_summary(path)

    return {
        "skipped": False,
        "reason": merged.get("reason"),
        "lookup": merged,
        "song": song,
        "applied": applied,
    }
