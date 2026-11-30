"""
MusicBrainz genre lookup (zero tokens).

Prefer release-group genres, then artist genres. Cache by artist MBID / name
and release-group MBID so batch fills stay cheap under the MB rate limit.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse

from music_lib import (
    ROOT,
    apply_genre,
    parse_year,
    read_tags,
    song_summary,
)
from year_lookup import (
    MusicBrainzClient,
    artist_query_variants,
    normalize_mb_text,
    strip_title_noise,
)

GENRE_CACHE_FILE = os.path.join(ROOT, "mb_genre_cache.json")

# Leftover junk from the old folksonomy-tag fallback (and close variants).
_SUSPICIOUS_GENRE_RE = re.compile(
    r"a\s*capp?ella|2008\s+universal\s+fire\s+victim",
    re.IGNORECASE,
)
_LUCENE_SPECIAL = re.compile(r"""[+\-!(){}\[\]^"~*?:\\/|&]""")
_SKIP_SECONDARY = {"live", "demo", "dj-mix", "bootleg", "audiobook", "interview"}
_ALBUM_PRIMARY = {"album", "ep", "single", "broadcast", "other"}


def is_suspicious_genre(genre: str | None) -> bool:
    """True for known junk leftover genre tags that should be force-refilled first."""
    text = (genre or "").strip()
    if not text:
        return False
    return bool(_SUSPICIOUS_GENRE_RE.search(text))


def load_genre_cache() -> dict:
    if not os.path.isfile(GENRE_CACHE_FILE):
        return {"artists": {}, "release_groups": {}}
    try:
        with open(GENRE_CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"artists": {}, "release_groups": {}}
    if not isinstance(data, dict):
        return {"artists": {}, "release_groups": {}}
    data.setdefault("artists", {})
    data.setdefault("release_groups", {})
    return data


def save_genre_cache(cache: dict) -> None:
    with open(GENRE_CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, sort_keys=True)


def pick_top_genre(items: list | None) -> str | None:
    """Pick highest-count genre/tag name; title-case for display."""
    if not items:
        return None
    scored: list[tuple[int, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or "").strip()
        if not name:
            continue
        count = int(item.get("count") or 0)
        scored.append((count, name))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], x[1].lower()))
    return _format_genre(scored[0][1])


def _format_genre(name: str) -> str:
    """Light normalization; preserve forms like R&B via str.title()."""
    return " ".join(name.split()).title()


def _artist_cache_keys(artist: str, artist_mbid: str | None) -> list[str]:
    keys = []
    if artist_mbid:
        keys.append(f"id:{artist_mbid}")
    norm = normalize_mb_text(artist or "").strip().lower()
    if norm:
        keys.append(f"name:{norm}")
    return keys


class GenreLookup:
    def __init__(self, mb: MusicBrainzClient | None = None):
        self.mb = mb or MusicBrainzClient()
        self.cache = load_genre_cache()

    def _cache_get_artist(self, artist: str, artist_mbid: str | None) -> dict | None:
        artists = self.cache.get("artists") or {}
        for key in _artist_cache_keys(artist, artist_mbid):
            if key in artists:
                return artists[key]
        return None

    def _cache_set_artist(
        self, artist: str, artist_mbid: str | None, payload: dict
    ) -> None:
        artists = self.cache.setdefault("artists", {})
        for key in _artist_cache_keys(artist, artist_mbid):
            artists[key] = payload
        save_genre_cache(self.cache)

    def _cache_get_rg(self, rg_mbid: str) -> dict | None:
        return (self.cache.get("release_groups") or {}).get(rg_mbid)

    def _cache_set_rg(self, rg_mbid: str, payload: dict) -> None:
        self.cache.setdefault("release_groups", {})[rg_mbid] = payload
        save_genre_cache(self.cache)

    def fetch_entity_genres(self, entity: str, mbid: str) -> list[dict] | None:
        """Return official MusicBrainz genres only (never folksonomy tags)."""
        params = urllib.parse.urlencode({"inc": "genres", "fmt": "json"})
        url = f"https://musicbrainz.org/ws/2/{entity}/{mbid}?{params}"
        data = self.mb._get_json(url)
        if not data or data.get("error"):
            return None
        return data.get("genres") or []

    def genres_for_artist(self, artist: str, artist_mbid: str | None) -> tuple[str | None, bool]:
        """
        Return (genre, ok). ok False only on transport failure when uncached.
        Cached misses return (None, True).
        """
        cached = self._cache_get_artist(artist, artist_mbid)
        if cached is not None:
            return cached.get("genre"), True

        mbid = artist_mbid
        if not mbid:
            mbid = self._resolve_artist_mbid(artist)
            if mbid is None:
                self._cache_set_artist(artist, None, {"genre": None, "mbid": None})
                return None, True

        items = self.fetch_entity_genres("artist", mbid)
        if items is None:
            return None, False
        genre = pick_top_genre(items)
        self._cache_set_artist(artist, mbid, {"genre": genre, "mbid": mbid})
        return genre, True

    def genres_for_release_group(self, rg_mbid: str) -> str | None:
        if not rg_mbid:
            return None
        cached = self._cache_get_rg(rg_mbid)
        if cached is not None:
            return cached.get("genre")
        items = self.fetch_entity_genres("release-group", rg_mbid)
        if items is None:
            return None
        genre = pick_top_genre(items)
        self._cache_set_rg(rg_mbid, {"genre": genre})
        return genre

    def _resolve_artist_mbid(self, artist: str) -> str | None:
        for artist_q in artist_query_variants(artist):
            query = f'artist:"{artist_q}"'
            params = urllib.parse.urlencode(
                {"query": query, "fmt": "json", "limit": "5"}
            )
            url = f"https://musicbrainz.org/ws/2/artist/?{params}"
            data = self.mb._get_json(url)
            if data is None:
                continue
            for a in data.get("artists") or []:
                score = int(a.get("score") or 0)
                if score >= 80 and a.get("id"):
                    return a["id"]
        return None

    def _search_recording_hint(self, artist: str, title: str) -> dict | None:
        """Best recording search hit with artist_mbid / release_group_mbid."""
        title_q = strip_title_noise(title)
        best: dict | None = None
        for artist_q in artist_query_variants(artist):
            query = f'recording:"{title_q}" AND artist:"{artist_q}"'
            params = urllib.parse.urlencode(
                {"query": query, "fmt": "json", "limit": "25"}
            )
            url = f"https://musicbrainz.org/ws/2/recording/?{params}"
            data = self.mb._get_json(url)
            if data is None:
                continue
            for rec in data.get("recordings") or []:
                score = int(rec.get("score") or 0)
                if score < 80:
                    continue
                credit = rec.get("artist-credit") or []
                artist_mbid = None
                if credit:
                    artist_mbid = (credit[0].get("artist") or {}).get("id")
                rg_mbid = None
                preferred_types = {"album", "single", "ep"}
                for rel in rec.get("releases") or []:
                    status = (rel.get("status") or "").lower()
                    rg = rel.get("release-group") or {}
                    primary = (rg.get("primary-type") or "").lower()
                    secondary = [s.lower() for s in (rg.get("secondary-types") or [])]
                    if status and status != "official":
                        continue
                    if "live" in secondary or "demo" in secondary:
                        continue
                    if primary in preferred_types and rg.get("id"):
                        rg_mbid = rg["id"]
                        break
                    if not rg_mbid and rg.get("id"):
                        rg_mbid = rg["id"]
                cand = {
                    "score": score,
                    "recording_id": rec.get("id"),
                    "artist_mbid": artist_mbid,
                    "release_group_mbid": rg_mbid,
                    "live": any(
                        "live" in ((rel.get("release-group") or {}).get("secondary-types") or [])
                        for rel in (rec.get("releases") or [])
                    ),
                }
                if best is None or cand["score"] > best["score"] or (
                    cand["score"] == best["score"]
                    and not cand["live"]
                    and best.get("live")
                ):
                    best = cand
            if best and best["score"] >= 95:
                break
        return best

    def lookup_genre(self, artist: str, title: str) -> dict:
        """
        Resolve genre for artist/title.
        Returns {ok, genre, source: "mb-rg"|"mb-artist"|None, reason}.
        """
        artist = (artist or "").strip()
        title = (title or "").strip()
        if not artist:
            return {
                "ok": True,
                "genre": None,
                "source": None,
                "reason": "missing_artist",
            }

        # Reuse cached artist genre (avoids a recording search per track in batches).
        cached = self._cache_get_artist(artist, None)
        if cached is not None and cached.get("genre"):
            return {
                "ok": True,
                "genre": cached.get("genre"),
                "source": "mb-artist",
                "reason": "artist_genre_cache",
                "artist_mbid": cached.get("mbid"),
                "release_group_mbid": None,
            }

        hint = self._search_recording_hint(artist, title) if title else None
        artist_mbid = (hint or {}).get("artist_mbid")
        rg_mbid = (hint or {}).get("release_group_mbid")

        if rg_mbid:
            genre = self.genres_for_release_group(rg_mbid)
            if genre:
                return {
                    "ok": True,
                    "genre": genre,
                    "source": "mb-rg",
                    "reason": "release_group_genre",
                    "artist_mbid": artist_mbid,
                    "release_group_mbid": rg_mbid,
                }

        genre, ok = self.genres_for_artist(artist, artist_mbid)
        if not ok:
            return {
                "ok": False,
                "genre": None,
                "source": None,
                "reason": "mb_error",
            }
        if genre:
            return {
                "ok": True,
                "genre": genre,
                "source": "mb-artist",
                "reason": "artist_genre",
                "artist_mbid": artist_mbid,
                "release_group_mbid": rg_mbid,
            }
        return {
            "ok": True,
            "genre": None,
            "source": None,
            "reason": "no_genre",
            "artist_mbid": artist_mbid,
            "release_group_mbid": rg_mbid,
        }


def fill_genre_for_path(
    path: str,
    *,
    lookup: GenreLookup | None = None,
    force: bool = False,
) -> dict:
    """
    Look up and optionally write genre for one file.
    Returns {skipped, applied, reason, genre, source, song}.
    """
    tags = read_tags(path)
    existing = (tags.get("genre") or "").strip()
    if existing and not force:
        return {
            "skipped": True,
            "applied": False,
            "reason": "has_genre",
            "genre": existing,
            "source": None,
            "song": song_summary(path),
        }

    gl = lookup or GenreLookup()
    result = gl.lookup_genre(tags.get("artist") or "", tags.get("title") or "")
    genre = result.get("genre")
    if not result.get("ok"):
        return {
            "skipped": False,
            "applied": False,
            "reason": result.get("reason") or "mb_error",
            "genre": None,
            "source": None,
            "song": song_summary(path),
        }
    if not genre:
        if force and existing:
            song = apply_genre(path, "", force=True)
            return {
                "skipped": False,
                "applied": True,
                "reason": "cleared_no_genre",
                "genre": "",
                "source": None,
                "song": song,
            }
        return {
            "skipped": False,
            "applied": False,
            "reason": result.get("reason") or "no_genre",
            "genre": None,
            "source": None,
            "song": song_summary(path),
        }

    song = apply_genre(path, genre, force=force)
    return {
        "skipped": False,
        "applied": True,
        "reason": result.get("reason"),
        "genre": genre,
        "source": result.get("source"),
        "song": song,
    }


def _lucene_phrase(text: str) -> str:
    cleaned = _LUCENE_SPECIAL.sub(" ", normalize_mb_text(text or ""))
    return " ".join(cleaned.split())


def _release_group_artist(rg: dict) -> str:
    parts: list[str] = []
    for credit in rg.get("artist-credit") or []:
        if not isinstance(credit, dict):
            continue
        name = (credit.get("name") or (credit.get("artist") or {}).get("name") or "").strip()
        join = credit.get("joinphrase")
        if name:
            parts.append(name)
        if join:
            parts.append(join)
        elif name:
            parts.append(" ")
    return "".join(parts).strip()


def _secondary_types(rg: dict) -> set[str]:
    return {str(item).lower() for item in (rg.get("secondary-types") or [])}


def _acceptable_release_group(rg: dict) -> bool:
    if int(rg.get("score") or 0) < 80:
        return False
    secondary = _secondary_types(rg)
    if secondary & _SKIP_SECONDARY:
        return False
    primary = (rg.get("primary-type") or "").lower()
    if primary and primary not in _ALBUM_PRIMARY:
        return False
    return True


def _rank_release_group(rg: dict, *, soundtrack: bool) -> tuple:
    secondary = _secondary_types(rg)
    primary = (rg.get("primary-type") or "").lower()
    is_soundtrack = "soundtrack" in secondary
    return (
        1 if soundtrack and is_soundtrack else 0,
        1 if rg.get("_constrained") else 0,
        1 if primary == "album" else 0,
        0 if "compilation" in secondary and not is_soundtrack else 1,
        int(rg.get("score") or 0),
    )


def _has_preferred(groups: list[dict], soundtrack: bool) -> bool:
    acceptable = [rg for rg in groups if _acceptable_release_group(rg)]
    if not acceptable:
        return False
    if not soundtrack:
        return True
    return any("soundtrack" in _secondary_types(rg) for rg in acceptable)


def _fetch_release_groups(mb: MusicBrainzClient, query: str) -> list | None:
    params = urllib.parse.urlencode({"query": query, "fmt": "json", "limit": "25"})
    url = f"https://musicbrainz.org/ws/2/release-group/?{params}"
    data = mb._get_json(url)
    if data is None:
        return None
    groups = data.get("release-groups")
    return groups if isinstance(groups, list) else []


def _search_album_groups(
    mb: MusicBrainzClient,
    album: str,
    album_artist: str,
    *,
    soundtrack: bool,
) -> tuple[list[dict], bool]:
    title = _lucene_phrase(album)
    if not title:
        return [], True
    artist_phrases: list[str] = []
    seen_artist: set[str] = set()
    for variant in artist_query_variants(album_artist):
        phrase = _lucene_phrase(variant)
        key = phrase.lower()
        if phrase and key not in seen_artist:
            seen_artist.add(key)
            artist_phrases.append(phrase)
    queries: list[tuple[str, bool]] = []
    if soundtrack:
        queries.extend(
            (f'releasegroup:"{title}" AND artist:"{phrase}" AND secondarytype:soundtrack', True)
            for phrase in artist_phrases
        )
        queries.append((f'releasegroup:"{title}" AND secondarytype:soundtrack', False))
    queries.extend(
        (f'releasegroup:"{title}" AND artist:"{phrase}"', True) for phrase in artist_phrases
    )
    queries.append((f'releasegroup:"{title}"', False))

    merged: list[dict] = []
    seen_ids: set[str] = set()
    any_ok = False
    for query, constrained in queries:
        groups = _fetch_release_groups(mb, query)
        if groups is None:
            continue
        any_ok = True
        for rg in groups:
            if not isinstance(rg, dict):
                continue
            rid = rg.get("id")
            if not rid or rid in seen_ids:
                continue
            seen_ids.add(rid)
            item = dict(rg)
            item["_constrained"] = constrained
            merged.append(item)
        if _has_preferred(merged, soundtrack):
            break
    if not any_ok and not merged:
        return [], False
    return merged, True


def _pick_release_group(groups: list[dict], *, soundtrack: bool) -> dict | None:
    acceptable = [rg for rg in groups if _acceptable_release_group(rg)]
    if not acceptable:
        return None
    acceptable.sort(key=lambda rg: _rank_release_group(rg, soundtrack=soundtrack), reverse=True)
    return acceptable[0]


def suggest_album(
    album: str,
    album_artist: str,
    *,
    soundtrack: bool = False,
    mb: MusicBrainzClient | None = None,
    lookup: GenreLookup | None = None,
) -> dict:
    """
    Suggest a year and official genre for an album from a MusicBrainz release-group.

    Does not write files, the catalog, or the per-song year cache.
    """
    album = " ".join((album or "").split())
    album_artist = " ".join((album_artist or "").split())
    empty = {
        "ok": True,
        "year": None,
        "genre": None,
        "release": None,
        "artist": None,
        "score": None,
        "reason": "no_match",
    }
    if not album:
        return empty

    gl = lookup or GenreLookup(mb)
    groups, ok = _search_album_groups(
        gl.mb, album, album_artist, soundtrack=soundtrack
    )
    if not ok:
        return {
            "ok": False,
            "year": None,
            "genre": None,
            "release": None,
            "artist": None,
            "score": None,
            "reason": "mb_error",
        }
    best = _pick_release_group(groups, soundtrack=soundtrack)
    if not best:
        return empty
    genre = gl.genres_for_release_group(str(best.get("id") or ""))
    genre = genre.strip() if isinstance(genre, str) else None
    return {
        "ok": True,
        "year": parse_year(best.get("first-release-date")),
        "genre": genre or None,
        "release": (best.get("title") or "").strip() or None,
        "artist": _release_group_artist(best) or None,
        "score": int(best.get("score") or 0),
        "reason": None,
    }
