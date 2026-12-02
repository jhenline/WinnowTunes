"""
OpenAI helpers: release-year lookup, and on-demand notes about a track.
"""

from __future__ import annotations

import json
import os
from typing import Any

from music_lib import parse_year

DEFAULT_MODEL = "gpt-4o-mini"

LOOKUP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "artist": {"type": ["string", "null"]},
        "title": {"type": ["string", "null"]},
        "year": {"type": ["integer", "null"]},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "notes": {"type": "string"},
    },
    "required": ["artist", "title", "year", "confidence", "notes"],
}

ABOUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "release_date": {"type": "string"},
        "story": {"type": "string"},
        "listen_for": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["release_date", "story", "listen_for", "confidence"],
}


def _assemble_about_note(song_title: str, artist_name: str, data: dict[str, Any]) -> str:
    release = (data.get("release_date") or "").strip() or "Unknown"
    story = (data.get("story") or "").strip()
    listen_for = (data.get("listen_for") or "").strip()
    lines = [
        f'**"{song_title}" — {artist_name}**',
        f"**Released:** {release}",
        "",
        "**The Story Behind the Song:**",
    ]
    if story:
        lines.extend(["", story])
    if listen_for:
        lines.extend(["", f"**Listen For:** {listen_for}"])
    return "\n".join(lines).strip()


def openai_configured() -> bool:
    return bool((os.environ.get("OPENAI_API_KEY") or "").strip())


def openai_model() -> str:
    return (os.environ.get("OPENAI_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL


def lookup_openai(
    artist: str,
    title: str,
    *,
    current_year: int | None = None,
) -> dict:
    """
    Return structured suggestion:
      {artist, title, year, confidence, notes, ok, reason}
    """
    if not openai_configured():
        return {
            "artist": None,
            "title": None,
            "year": None,
            "confidence": "low",
            "notes": "",
            "ok": False,
            "reason": "missing_api_key",
        }

    try:
        from openai import OpenAI
    except ImportError:
        return {
            "artist": None,
            "title": None,
            "year": None,
            "confidence": "low",
            "notes": "",
            "ok": False,
            "reason": "openai_package_missing",
        }

    year_hint = str(current_year) if current_year is not None else "unknown"
    system = (
        "You are a music metadata expert. Given a song's artist and title from a "
        "personal singles library, return the original studio release year and "
        "canonical artist/title spelling.\n"
        "Rules:\n"
        "- Use the earliest widely released studio single/album year, not remaster, "
        "reissue, compilation, live, or deluxe-edition years.\n"
        "- Prefer well-known original chart/album release years for classic pop/rock.\n"
        "- Normalize artist/title to common catalog spelling (fix obvious typos; "
        "keep featured-artist credits only if essential).\n"
        "- If unsure, set year to null and confidence to low. Do not invent data.\n"
        "- confidence high only when you are sure of the original release year."
    )
    user = (
        f"Artist: {artist}\n"
        f"Title: {title}\n"
        f"Current tagged/filename year (may be wrong): {year_hint}\n"
    )

    try:
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"].strip())
        resp = client.chat.completions.create(
            model=openai_model(),
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "song_year_lookup",
                    "strict": True,
                    "schema": LOOKUP_SCHEMA,
                },
            },
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        content = resp.choices[0].message.content or "{}"
        data = json.loads(content)
    except Exception as e:
        return {
            "artist": None,
            "title": None,
            "year": None,
            "confidence": "low",
            "notes": "",
            "ok": False,
            "reason": f"api_error:{e}",
        }

    year = parse_year(data.get("year"))
    conf = data.get("confidence") or "low"
    if conf not in ("high", "medium", "low"):
        conf = "low"

    out_artist = data.get("artist")
    out_title = data.get("title")
    if isinstance(out_artist, str):
        out_artist = out_artist.strip() or None
    else:
        out_artist = None
    if isinstance(out_title, str):
        out_title = out_title.strip() or None
    else:
        out_title = None

    return {
        "artist": out_artist,
        "title": out_title,
        "year": year,
        "confidence": conf,
        "notes": (data.get("notes") or "").strip(),
        "ok": True,
        "reason": "ok",
    }


def about_track(
    artist: str,
    title: str,
    *,
    album: str = "",
    year: int | None = None,
) -> dict:
    """
    Return a Casey Kasem–style radio background note:
      {song, artist, confidence, ok, reason}

    ``song`` is the full formatted markdown narrative; ``artist`` is always empty.
    Does not quote lyrics. Does not invent facts.
    """
    if not openai_configured():
        return {
            "song": "",
            "artist": "",
            "confidence": "low",
            "ok": False,
            "reason": "missing_api_key",
        }

    try:
        from openai import OpenAI
    except ImportError:
        return {
            "song": "",
            "artist": "",
            "confidence": "low",
            "ok": False,
            "reason": "openai_package_missing",
        }

    album_hint = album.strip() or "unknown"
    year_hint = str(year) if year is not None else "unknown"
    system = (
        "You are channeling the warm, earnest, storytelling style of legendary radio "
        "host Casey Kasem. Given a song title and an artist, introduce the track with "
        "its exact release date and share a captivating, quirky, or deeply human "
        "behind-the-scenes story about the song and the artist.\n"
        "STRICT RULES:\n"
        "- release_date: Month Day, Year, or Year only if the exact day is unverified.\n"
        "- story: warm, enthusiastic, conversational, dramatic—build a little suspense "
        "before the twist. Avoid dry encyclopedic phrasing or generic filler "
        '("This iconic hit..."). Write for the ear.\n'
        "- Do not quote lyrics, print a lyric sheet, or reproduce long quotations.\n"
        "- DO NOT invent facts. If verified trivia is scarce, pivot smoothly to a vivid "
        "story about the song's lyrics, mood, or musical arrangement.\n"
        "- story + listen_for together must stay under 160 words.\n"
        "- listen_for: one sentence on a cool sonic detail, hidden instrument, or vocal "
        "quirk in the mix.\n"
        "- confidence high only when release date and story are well established; "
        "medium when some details are approximate; low when mostly inferring mood/arrangement.\n"
        "- Album and year hints from the user may be wrong."
    )
    user = (
        f"Song: {title}\n"
        f"Artist: {artist}\n"
        f"Album hint: {album_hint}\n"
        f"Year hint: {year_hint}\n"
    )

    try:
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"].strip())
        resp = client.chat.completions.create(
            model=openai_model(),
            temperature=0.7,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "track_about",
                    "strict": True,
                    "schema": ABOUT_SCHEMA,
                },
            },
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        content = resp.choices[0].message.content or "{}"
        data = json.loads(content)
    except Exception as e:
        return {
            "song": "",
            "artist": "",
            "confidence": "low",
            "ok": False,
            "reason": f"api_error:{e}",
        }

    conf = data.get("confidence") or "low"
    if conf not in ("high", "medium", "low"):
        conf = "low"
    assembled = _assemble_about_note(title, artist, data)
    if not (data.get("story") or "").strip() and not (data.get("listen_for") or "").strip():
        return {
            "song": "",
            "artist": "",
            "confidence": "low",
            "ok": True,
            "reason": "ok",
        }
    return {
        "song": assembled,
        "artist": "",
        "confidence": conf,
        "ok": True,
        "reason": "ok",
    }
