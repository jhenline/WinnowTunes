"""
OpenAI structured lookup for original release year + canonical artist/title.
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
