"""
Improved MusicBrainz year lookup with candidate scoring and confidence.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

from music_lib import (
    cache_key,
    load_cache,
    load_meta,
    parse_year,
    save_cache,
    save_meta,
    tag_year_fallback,
    utc_now_iso,
)

MB_USER_AGENT = "Coda/1.0 (local; year_lookup.py)"
MB_RATE_LIMIT_SECS = 1.1

TITLE_SUFFIX_RE = re.compile(
    r"\s*\((?:"
    r"remix|remaster|remastered|album version|single version|original version|"
    r"long version|short version|stereo|mono|vocal|instrumental|"
    r"radio edit|extended(?: version)?|from .*?|"
    r"\d{4}\s*remaster(?:ed)?"
    r")\)\s*$",
    re.IGNORECASE,
)


def normalize_mb_text(text: str) -> str:
    """Normalize punctuation that often breaks MusicBrainz search."""
    for src, dst in (
        ("\u2010", "-"),
        ("\u2011", "-"),
        ("\u2012", "-"),
        ("\u2013", "-"),
        ("\u2014", "-"),
        ("\u2212", "-"),
        ("\u2018", "'"),
        ("\u2019", "'"),
        ("\u201c", '"'),
        ("\u201d", '"'),
        ("\u2026", "..."),
    ):
        text = text.replace(src, dst)
    return text


def strip_title_noise(title: str) -> str:
    title = normalize_mb_text(title)
    prev = None
    while prev != title:
        prev = title
        title = TITLE_SUFFIX_RE.sub("", title).strip()
    return title


def artist_query_variants(artist: str) -> list[str]:
    """Return artist strings to try (full credit, then simplified)."""
    artist = normalize_mb_text(artist).strip()
    variants = [artist]
    # "Neil Young & The Stray Gators" → "Neil Young"
    simplified = re.split(
        r"\s+(?:&|and|feat\.?|ft\.?|with)\s+",
        artist,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip()
    if simplified and simplified.lower() != artist.lower():
        variants.append(simplified)
    # Drop leading "The "
    if simplified.lower().startswith("the "):
        variants.append(simplified[4:].strip())
    # Dedupe preserving order
    seen = set()
    out = []
    for v in variants:
        key = v.lower()
        if v and key not in seen:
            seen.add(key)
            out.append(v)
    return out


class MusicBrainzClient:
    def __init__(self):
        self._last_request = 0.0
        self._request_lock = threading.Lock()

    def _throttle(self):
        elapsed = time.monotonic() - self._last_request
        if elapsed < MB_RATE_LIMIT_SECS:
            time.sleep(MB_RATE_LIMIT_SECS - elapsed)

    def pace(self) -> None:
        """Reserve the next slot in the shared one-request-per-second budget."""
        with self._request_lock:
            self._throttle()
            self._last_request = time.monotonic()

    def _get_json(self, url: str, retries: int = 5) -> dict | None:
        with self._request_lock:
            return self._request_json(url, retries)

    def _request_json(self, url: str, retries: int = 5) -> dict | None:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": MB_USER_AGENT, "Accept": "application/json"},
        )
        delay = 2.0
        for attempt in range(retries):
            self._throttle()
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    self._last_request = time.monotonic()
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_request = time.monotonic()
                if e.code in (429, 503) and attempt < retries - 1:
                    time.sleep(delay)
                    delay = min(delay * 2, 30.0)
                    continue
                print(f"  [mb] HTTP {e.code}: {url}")
                return None
            except (
                urllib.error.URLError,
                TimeoutError,
                json.JSONDecodeError,
                http.client.HTTPException,
                ConnectionError,
                OSError,
            ) as e:
                self._last_request = time.monotonic()
                if attempt < retries - 1:
                    time.sleep(delay)
                    delay = min(delay * 2, 30.0)
                    continue
                print(f"  [mb] request failed: {e}")
                return None
        return None

    def _parse_recording_candidates(
        self, recordings: list, fallback_artist: str, fallback_title: str
    ) -> list[dict]:
        candidates: list[dict] = []
        for rec in recordings or []:
            score = int(rec.get("score") or 0)
            if score < 80:
                continue

            releases = rec.get("releases") or []
            official_years: list[int] = []
            any_official = False
            only_bootleg = bool(releases)
            release_hint = ""
            for rel in releases:
                status = (rel.get("status") or "").lower()
                title = rel.get("title") or ""
                if not release_hint:
                    release_hint = title
                y = parse_year(rel.get("date"))
                if status == "official":
                    any_official = True
                    only_bootleg = False
                    if y is not None:
                        official_years.append(y)
                elif status and status != "bootleg":
                    only_bootleg = False
                elif not status:
                    only_bootleg = False

            if only_bootleg:
                continue

            if official_years:
                y = min(official_years)
            else:
                y = parse_year(rec.get("first-release-date"))
            if y is None:
                continue

            credit = rec.get("artist-credit") or []
            artist_name = " ".join(
                (c.get("name") or c.get("artist", {}).get("name") or "")
                for c in credit
            ).strip() or fallback_artist
            rec_title = rec.get("title") or fallback_title

            hint_l = release_hint.lower()
            title_l = (rec_title or "").lower()
            is_live_or_archive = any(
                w in hint_l or w in title_l
                for w in ("live", "archive", "bootleg", "demo", "session", "unplugged")
            )
            if not any_official:
                is_live_or_archive = True

            candidates.append(
                {
                    "year": y,
                    "score": score,
                    "title": rec_title,
                    "artist": artist_name,
                    "recording_id": rec.get("id"),
                    "release_hint": release_hint,
                    "live_or_archive": is_live_or_archive,
                }
            )
        return candidates

    def complete_cart_title(self, artist: str, title: str) -> str | None:
        """Full recording title when a station cart name is a prefix of exactly one song.

        Returns None when the cart title is already complete, the lookup fails,
        or more than one song matches.
        """
        from csv_match import _artist_compatible, normalize_name

        cart = normalize_name(title)
        words = cart.split()
        if len(words) < 3:
            return None

        def lucene(value: str) -> str:
            return re.sub(r'([+\-!(){}\[\]^"~*?:\\/])', r"\\\1", value)

        recording = " AND ".join(f"recording:{lucene(word)}" for word in words)
        found: dict[str, tuple[int, str]] = {}
        for artist_q in artist_query_variants(artist):
            query = f'artist:"{lucene(artist_q)}" AND {recording}'
            params = urllib.parse.urlencode({"query": query, "fmt": "json", "limit": "25"})
            data = self._get_json(f"https://musicbrainz.org/ws/2/recording/?{params}")
            if not data:
                continue
            for rec in data.get("recordings") or []:
                if int(rec.get("score") or 0) < 90:
                    continue
                credit = " ".join(
                    (part.get("name") or part.get("artist", {}).get("name") or "")
                    for part in (rec.get("artist-credit") or [])
                ).strip()
                if not _artist_compatible(normalize_name(artist), normalize_name(credit)):
                    continue
                raw = strip_title_noise(rec.get("title") or "")
                full = normalize_name(raw)
                if not full.startswith(cart + " "):
                    continue
                score = int(rec.get("score") or 0)
                current = found.get(full)
                if current is None or score > current[0] or (score == current[0] and len(raw) < len(current[1])):
                    found[full] = (score, raw)
            if found:
                break
        if len(found) != 1:
            return None
        return next(iter(found.values()))[1]

    def search_recordings(self, artist: str, title: str) -> tuple[list[dict], bool]:
        """
        Return (candidates, ok).
        Each candidate: {year, score, title, artist, recording_id, release_hint}
        ok is False on transport/API failure.
        """
        title_q = strip_title_noise(title)
        any_ok = False
        merged: list[dict] = []
        seen_ids: set[str] = set()

        for artist_q in artist_query_variants(artist):
            query = f'recording:"{title_q}" AND artist:"{artist_q}"'
            params = urllib.parse.urlencode(
                {"query": query, "fmt": "json", "limit": "100"}
            )
            url = f"https://musicbrainz.org/ws/2/recording/?{params}"
            data = self._get_json(url)
            if data is None:
                continue
            any_ok = True
            for cand in self._parse_recording_candidates(
                data.get("recordings") or [], artist, title
            ):
                rid = cand.get("recording_id") or f"{cand['year']}:{cand['score']}:{cand['title']}"
                if rid in seen_ids:
                    continue
                seen_ids.add(rid)
                merged.append(cand)

        if not any_ok and not merged:
            return [], False

        # Prefer studio / non-archive, then score, then earlier year
        merged.sort(
            key=lambda c: (
                1 if c.get("live_or_archive") else 0,
                -c["score"],
                c["year"],
            )
        )
        return merged[:20], True

    def official_release_year(self, recording_id: str) -> int | None:
        """
        Earliest Official Album/Single/EP date for a recording.
        Skips bootlegs, live, and compilation-only releases.
        """
        if not recording_id:
            return None
        params = urllib.parse.urlencode(
            {"inc": "releases+release-groups", "fmt": "json"}
        )
        url = f"https://musicbrainz.org/ws/2/recording/{recording_id}?{params}"
        data = self._get_json(url)
        if not data:
            return None

        preferred_types = {"album", "single", "ep"}
        years_studio: list[int] = []
        years_compilation: list[int] = []

        for rel in data.get("releases") or []:
            status = (rel.get("status") or "").lower()
            if status != "official":
                continue
            rg = rel.get("release-group") or {}
            primary = (rg.get("primary-type") or "").lower()
            secondary = [s.lower() for s in (rg.get("secondary-types") or [])]
            if "live" in secondary or "dj-mix" in secondary or "demo" in secondary:
                continue
            y = parse_year(rel.get("date")) or parse_year(rg.get("first-release-date"))
            if y is None:
                continue
            if "compilation" in secondary:
                years_compilation.append(y)
                continue
            if primary in preferred_types:
                years_studio.append(y)

        if years_studio:
            return min(years_studio)
        if years_compilation:
            return min(years_compilation)
        # Do not fall back to recording first-release-date — often a bootleg date.
        return None

    def refine_ambiguous_year(self, candidates: list[dict]) -> tuple[int | None, list[dict]]:
        """
        For ambiguous candidate sets, inspect recording release-groups.
        Checks early high-score candidates first; returns (year, annotated_candidates).
        """
        annotated = list(candidates)
        # Walk early → later so original studio releases are inspected before reissues
        to_check = [
            c
            for c in annotated
            if c.get("score", 0) >= 90 and not c.get("live_or_archive") and c.get("recording_id")
        ]
        to_check.sort(key=lambda c: (c.get("year") or 9999, -c.get("score", 0)))

        official_years: list[int] = []
        checked = 0
        found_studio = 0
        for cand in to_check:
            if checked >= 8:
                break
            # Once we have a couple of official studio years, stop spending API calls
            if found_studio >= 2 and checked >= 4:
                break
            checked += 1
            y = self.official_release_year(cand["recording_id"])
            if y is not None:
                cand["official_year"] = y
                official_years.append(y)
                found_studio += 1

        if not official_years:
            return None, annotated
        counts = Counter(official_years)
        best_year, best_count = counts.most_common(1)[0]
        tied = [y for y, n in counts.items() if n == best_count]
        return min(tied), annotated

    def earliest_year(self, artist: str, title: str) -> tuple[int | None, bool]:
        """Compat shim for retag_album: (year, ok)."""
        result = lookup_year(artist, title, mb=self, use_cache=False, write_cache=False)
        if not result["ok"]:
            return None, False
        return result["year"], True


def score_confidence(candidates: list[dict]) -> tuple[int | None, str, str]:
    """
    Pick a year and confidence from candidates.
    Returns (year, confidence, reason).
    """
    if not candidates:
        return None, "missing", "no_candidates"

    # Prefer non-live/archive candidates when available
    studio = [c for c in candidates if not c.get("live_or_archive")]
    base = studio if studio else candidates

    # If refine step attached official_year, prefer those
    official = [c["official_year"] for c in base if c.get("official_year") is not None]
    if official:
        counts = Counter(official)
        best_year, best_count = counts.most_common(1)[0]
        tied = sorted(y for y, n in counts.items() if n == best_count)
        year = tied[0]
        conf = "high" if best_count >= 2 or len(set(official)) == 1 else "medium"
        return year, conf, "official_release_group"

    strong = [c for c in base if c["score"] >= 90]
    pool = strong if strong else [c for c in base if c["score"] >= 85]
    if not pool:
        pool = base[:3]

    years = [c["year"] for c in pool]
    counts = Counter(years)
    most_common_year, most_count = counts.most_common(1)[0]
    unique_years = set(years)

    top = pool[0]

    # Wide span → mark ambiguous so caller can refine via release-groups
    if len(unique_years) > 1:
        strong_years = sorted({c["year"] for c in pool if c["score"] >= 90})
        if len(strong_years) >= 2 and strong_years[-1] - strong_years[0] >= 10:
            return strong_years[0], "medium", "needs_refine_span"

    if len(unique_years) == 1:
        if top["score"] >= 95 or (top["score"] >= 90 and most_count >= 2):
            return most_common_year, "high", "unanimous_strong"
        if top["score"] >= 90:
            return most_common_year, "high", "single_strong"
        return most_common_year, "medium", "unanimous_weak"

    if top["score"] >= 95 and counts[top["year"]] >= most_count:
        rivals = [c for c in pool if c["year"] != top["year"] and c["score"] >= 90]
        if rivals:
            return top["year"], "medium", "top_score_with_rivals"
        return top["year"], "high", "top_score_clear"

    if most_count >= 2 and most_common_year == top["year"]:
        return most_common_year, "medium", "majority_with_top"

    if top["score"] >= 90:
        return top["year"], "medium", "ambiguous_variants"

    return top["year"], "low", "weak_match"


def lookup_year(
    artist: str,
    title: str,
    *,
    mb: MusicBrainzClient | None = None,
    tags: dict | None = None,
    use_cache: bool = True,
    write_cache: bool = True,
    force: bool = False,
) -> dict:
    """
    Full lookup returning year, confidence, source, candidates, ok.
    """
    mb = mb or MusicBrainzClient()
    key = cache_key(artist, title)
    cache = load_cache() if use_cache else {}

    if use_cache and not force and key in cache and cache[key] is not None:
        y = parse_year(cache[key])
        return {
            "year": y,
            "confidence": "medium",
            "source": "mb",
            "candidates": [{"year": y, "score": None, "title": title, "artist": artist, "from_cache": True}],
            "ok": True,
            "reason": "cache_hit",
        }

    candidates, ok = mb.search_recordings(artist, title)
    if not ok:
        # Fall back to tags without caching failure
        y = tag_year_fallback(tags or {})
        return {
            "year": y,
            "confidence": "low" if y is not None else "missing",
            "source": "tag" if y is not None else "missing",
            "candidates": [],
            "ok": False,
            "reason": "api_failure",
        }

    year, confidence, reason = score_confidence(candidates)
    if reason in ("needs_refine_span", "ambiguous_variants", "top_score_with_rivals"):
        refined, candidates = mb.refine_ambiguous_year(candidates)
        if refined is not None:
            year, confidence, reason = score_confidence(candidates)
            if reason != "official_release_group":
                year, confidence, reason = refined, "medium", "refined_official"

    if write_cache:
        cache = load_cache()
        cache[key] = year
        save_cache(cache)

    if year is None:
        y = tag_year_fallback(tags or {})
        return {
            "year": y,
            "confidence": "low" if y is not None else "missing",
            "source": "tag" if y is not None else "missing",
            "candidates": candidates,
            "ok": True,
            "reason": "no_mb_year_tag_fallback" if y else "no_mb_year",
        }

    return {
        "year": year,
        "confidence": confidence,
        "source": "mb",
        "candidates": candidates,
        "ok": True,
        "reason": reason,
    }


def resolve_year(
    artist: str,
    title: str,
    tags: dict,
    cache: dict,
    mb: MusicBrainzClient,
    use_mb: bool,
    meta: dict | None = None,
) -> tuple[int | None, str]:
    """
    Return (year, source) for retag_album.
    Prefer verified/high songs_meta, then cache, then live MB, then tags.
    """
    key = cache_key(artist, title)
    meta = meta if meta is not None else load_meta()
    entry = meta.get(key) or {}

    if entry.get("verified") and entry.get("year") is not None:
        return parse_year(entry["year"]), "meta"
    if entry.get("confidence") == "high" and entry.get("year") is not None:
        return parse_year(entry["year"]), "meta"

    if key in cache:
        cached = cache[key]
        if cached is None:
            pass
        else:
            y = parse_year(cached)
            if y is not None:
                return y, "mb"

    if use_mb and key not in cache:
        result = lookup_year(
            artist,
            title,
            mb=mb,
            tags=tags,
            use_cache=False,
            write_cache=False,
        )
        if result["ok"]:
            cache[key] = result["year"]
            # Persist meta suggestion without overwriting verified
            if not entry.get("verified"):
                meta[key] = {
                    **entry,
                    "artist": artist,
                    "title": title,
                    "year": result["year"],
                    "confidence": result["confidence"],
                    "verified": False,
                    "source": result["source"],
                    "candidates": result.get("candidates") or [],
                    "notes": entry.get("notes", ""),
                    "updated_at": utc_now_iso(),
                }
                save_meta(meta)
            if result["year"] is not None and result["source"] == "mb":
                return result["year"], "mb"

    y = tag_year_fallback(tags)
    if y is not None:
        return y, "tag"
    return None, "missing"


def apply_lookup_to_meta(
    artist: str,
    title: str,
    result: dict,
    *,
    overwrite_verified: bool = False,
) -> dict | None:
    """Update songs_meta from a lookup result. Returns entry or None if skipped."""
    key = cache_key(artist, title)
    meta = load_meta()
    entry = meta.get(key) or {}
    if entry.get("verified") and not overwrite_verified:
        return None

    meta[key] = {
        **entry,
        "artist": artist,
        "title": title,
        "year": result.get("year"),
        "confidence": result.get("confidence", "low"),
        "verified": False,
        "source": result.get("source", "mb"),
        "candidates": result.get("candidates") or [],
        "notes": entry.get("notes", ""),
        "updated_at": utc_now_iso(),
    }
    save_meta(meta)
    return meta[key]
