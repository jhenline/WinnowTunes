"""Find, cache, and store one cover image per album.

Order: a picture already sitting beside the album, then an embedded picture,
then the Cover Art Archive. The cache is art/{album_id}.jpg. A fetched or
extracted image is also written to folder.jpg in that album's directory when
the directory does not already have a cover file.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

from catalog import album_art_jobs, set_album_cover
from music_lib import MUSIC_DIR, ROOT, collection_name, parse_year, shelf_label
from year_lookup import MusicBrainzClient, artist_query_variants, normalize_mb_text

ART_DIR = os.path.join(ROOT, "art")
_ART_LOCK = threading.Lock()
_MBID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_LUCENE_SPECIAL = re.compile(r"""[+\-!(){}\[\]^"~*?:\\/|&]""")
_BRACKET_RE = re.compile(r"\s*[\[(].*?[\])]\s*")
_SIDECAR_NAMES = (
    "folder.jpg",
    "folder.jpeg",
    "folder.png",
    "folder.webp",
    "cover.jpg",
    "cover.jpeg",
    "cover.png",
    "cover.webp",
    "front.jpg",
    "front.jpeg",
    "front.png",
    "front.webp",
)
_SKIP_ARTISTS = {"soundtracks", "soundtrack", "various", "various artists"}
_AUDIO_EXT = {".mp3", ".flac"}
_MAX_IMAGE_BYTES = 8_000_000
_CAA_ROOT = "https://coverartarchive.org"
_PICKER_RELEASES = 8
_PICKER_OTHER_IMAGES = 3
_ALLOWED_IMAGE_HOSTS = frozenset({"coverartarchive.org", "archive.org"})


class _LimitedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed_image_url(newurl):
            raise urllib.error.URLError("blocked redirect host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_IMAGE_OPENER = urllib.request.build_opener(_LimitedRedirect)


def art_path(album_id: int) -> str:
    return os.path.join(ART_DIR, f"{int(album_id)}.jpg")


def ensure_album_art(
    album_id: int,
    *,
    mb: MusicBrainzClient,
    force: bool = False,
) -> dict:
    """Return {status, path, source} for one album. status is present, missing, or failed."""
    with _ART_LOCK:
        return _ensure_locked(album_id, mb=mb, force=force)


def fill_album_art(
    *,
    mb: MusicBrainzClient,
    limit: int | None = None,
    force: bool = False,
) -> dict:
    """Resolve albums that have no cover yet. force also retries misses."""
    jobs = album_art_jobs(force=force)
    if limit is not None:
        jobs = jobs[:limit]
    found = missing = failed = 0
    albums: list[dict] = []
    for job in jobs:
        outcome = ensure_album_art(job["id"], mb=mb, force=force)
        status = outcome["status"]
        if status == "present":
            found += 1
        elif status == "missing":
            missing += 1
        else:
            failed += 1
        albums.append(
            {
                "id": job["id"],
                "title": job["title"],
                "artist": job["artist"],
                "status": status,
                "source": outcome.get("source"),
            }
        )
    return {"found": found, "missing": missing, "failed": failed, "albums": albums}


def list_art_candidates(
    album_id: int,
    *,
    mb: MusicBrainzClient,
    title: str | None = None,
    artist: str | None = None,
) -> dict:
    """Return local and Cover Art Archive choices for one album."""
    with _ART_LOCK:
        return _list_candidates_locked(album_id, mb=mb, title=title, artist=artist)


def apply_art_candidate(
    album_id: int,
    *,
    mb: MusicBrainzClient,
    source: str,
    release_id: str | None = None,
    image_id: str | int | None = None,
) -> dict:
    """Write a chosen cover to the cache and overwrite folder.jpg."""
    with _ART_LOCK:
        return _apply_candidate_locked(
            album_id,
            mb=mb,
            source=source,
            release_id=release_id,
            image_id=image_id,
        )


def local_art_preview(album_id: int, source: str) -> dict:
    """JPEG path or bytes for a local picker thumbnail."""
    with _ART_LOCK:
        return _preview_locked(album_id, source)


def _list_candidates_locked(
    album_id: int,
    *,
    mb: MusicBrainzClient,
    title: str | None,
    artist: str | None,
) -> dict:
    jobs = album_art_jobs(album_id)
    if not jobs:
        return {"status": "missing", "candidates": [], "failed": False}
    job = jobs[0]
    search_title = (title or "").strip() or job["title"]
    search_artist = (artist or "").strip() or job["artist"]
    candidates = _local_candidates(album_id, job)
    remote, failed = _remote_candidates(
        job, mb=mb, title=search_title, artist=search_artist
    )
    candidates.extend(remote)
    return {"status": "ok", "candidates": candidates, "failed": failed}


def _preview_locked(album_id: int, source: str) -> dict:
    jobs = album_art_jobs(album_id)
    if not jobs:
        return {"status": "missing"}
    job = jobs[0]
    kind = (source or "").strip().lower()
    if kind == "cache":
        path = art_path(album_id)
        if os.path.isfile(path):
            return {"status": "present", "path": path}
        return {"status": "missing"}
    if kind == "sidecar":
        sidecar = _sidecar_for_paths(job["paths"])
        jpeg = _to_jpeg(_read_file(sidecar)) if sidecar else None
        if jpeg:
            return {"status": "present", "data": jpeg}
        return {"status": "missing"}
    if kind == "embedded":
        for path in job["paths"]:
            jpeg = _to_jpeg(_embedded_bytes(path))
            if jpeg:
                return {"status": "present", "data": jpeg}
        return {"status": "missing"}
    return {"status": "invalid"}


def _apply_candidate_locked(
    album_id: int,
    *,
    mb: MusicBrainzClient,
    source: str,
    release_id: str | None,
    image_id: str | int | None,
) -> dict:
    jobs = album_art_jobs(album_id)
    if not jobs:
        return {"status": "missing"}
    job = jobs[0]
    kind = (source or "").strip().lower()
    image = None
    if kind == "cache":
        image = _to_jpeg(_read_file(art_path(album_id)))
    elif kind == "sidecar":
        sidecar = _sidecar_for_paths(job["paths"])
        image = _to_jpeg(_read_file(sidecar)) if sidecar else None
    elif kind == "embedded":
        for path in job["paths"]:
            image = _to_jpeg(_embedded_bytes(path))
            if image:
                break
    elif kind == "caa":
        image, err = _caa_image_bytes(mb, release_id, image_id)
        if err == "invalid":
            return {"status": "invalid", "error": "Choose a Cover Art Archive image"}
        if err == "failed":
            return {"status": "failed", "error": "Could not download that cover"}
        if err == "missing":
            return {"status": "invalid", "error": "That cover is no longer available"}
    else:
        return {"status": "invalid", "error": "Unknown cover source"}
    if not image:
        return {"status": "failed", "error": "Could not read that cover"}
    cache = art_path(album_id)
    try:
        _write_bytes(cache, image)
    except OSError as exc:
        print(f"  [art] could not write cache: {exc}", file=sys.stderr)
        return {"status": "failed", "error": "Could not save that cover"}
    _maybe_write_folder(job["paths"], image, None, overwrite=True)
    set_album_cover(album_id, "present")
    try:
        stamp = int(os.path.getmtime(cache))
    except OSError:
        stamp = None
    print(f"  [art] {job['artist']} — {job['title']}: picked {kind}", file=sys.stderr)
    return {"status": "present", "path": cache, "source": kind, "t": stamp}


def _local_candidates(album_id: int, job: dict) -> list[dict]:
    out: list[dict] = []
    cache = art_path(album_id)
    if os.path.isfile(cache):
        out.append(
            _candidate(
                source="cache",
                thumb=f"/api/library/albums/{album_id}/art/preview?source=cache",
                types=["Current"],
                release=job["title"],
                artist=job["artist"],
            )
        )
    sidecar = _sidecar_for_paths(job["paths"])
    if sidecar:
        out.append(
            _candidate(
                source="sidecar",
                thumb=f"/api/library/albums/{album_id}/art/preview?source=sidecar",
                types=[_sidecar_label(sidecar)],
                release=job["title"],
                artist=job["artist"],
            )
        )
    for path in job["paths"]:
        if not _embedded_bytes(path):
            continue
        out.append(
            _candidate(
                source="embedded",
                thumb=f"/api/library/albums/{album_id}/art/preview?source=embedded",
                types=["Embedded"],
                release=job["title"],
                artist=job["artist"],
            )
        )
        break
    return out


def _remote_candidates(
    job: dict,
    *,
    mb: MusicBrainzClient,
    title: str,
    artist: str,
) -> tuple[list[dict], bool]:
    out: list[dict] = []
    failed = False
    soundtrack = _is_soundtrack(artist or job["artist"], job["paths"])
    releases = _search_releases(
        mb, title, artist, soundtrack=soundtrack, collect_all=True
    )
    if releases is None:
        failed = True
        releases = []

    ordered: list[dict] = []
    seen: set[str] = set()
    for mbid in _release_mbids(job["paths"])[:3]:
        if mbid in seen:
            continue
        seen.add(mbid)
        meta = _release_from_list(releases, mbid)
        if meta is None:
            looked, look_failed = _lookup_release_meta(mb, mbid)
            if look_failed:
                failed = True
            meta = looked or {"id": mbid, "title": title}
        ordered.append(meta)
    for release in releases:
        mbid = _clean_mbid(str(release.get("id") or ""))
        if not mbid or mbid in seen:
            continue
        seen.add(mbid)
        ordered.append(release)
        if len(ordered) >= _PICKER_RELEASES:
            break

    for release in ordered:
        mbid = _clean_mbid(str(release.get("id") or ""))
        if not mbid:
            continue
        images, img_failed = _caa_images(mb, mbid)
        if img_failed:
            failed = True
            continue
        caption = _release_caption(release, fallback_title=title, fallback_artist=artist)
        for image in _pick_caa_images(images):
            cand = _caa_candidate(mbid, image, caption)
            if cand:
                out.append(cand)
    return out, failed


def _candidate(
    *,
    source: str,
    thumb: str,
    types: list[str],
    release: str,
    artist: str,
    year: int | None = None,
    country: str = "",
    release_id: str | None = None,
    image_id: str | None = None,
) -> dict:
    item = {
        "id": source if source != "caa" else f"caa:{release_id}:{image_id}",
        "source": source,
        "thumb": thumb,
        "types": types,
        "release": release or "",
        "artist": artist or "",
        "year": year,
        "country": country or "",
    }
    if release_id:
        item["release_id"] = release_id
    if image_id:
        item["image_id"] = image_id
    return item


def _sidecar_label(path: str) -> str:
    name = os.path.basename(path).lower()
    if name.startswith("folder"):
        return "Folder"
    if name.startswith("cover"):
        return "Cover"
    return "Front"


def _release_from_list(releases: list[dict], mbid: str) -> dict | None:
    for release in releases:
        if _clean_mbid(str(release.get("id") or "")) == mbid:
            return release
    return None


def _lookup_release_meta(mb: MusicBrainzClient, mbid: str) -> tuple[dict | None, bool]:
    data = mb._get_json(
        f"https://musicbrainz.org/ws/2/release/{mbid}?inc=artist-credits&fmt=json"
    )
    if data is None:
        return None, True
    if not isinstance(data, dict):
        return None, False
    return data, False


def _release_caption(release: dict, *, fallback_title: str, fallback_artist: str) -> dict:
    return {
        "release": (release.get("title") or "").strip() or fallback_title,
        "artist": _credit_name(release) or fallback_artist,
        "year": parse_year(release.get("date")),
        "country": (release.get("country") or "").strip(),
    }


def _credit_name(release: dict) -> str:
    parts: list[str] = []
    for item in release.get("artist-credit") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or (item.get("artist") or {}).get("name") or ""
        parts.append(str(name))
        parts.append(str(item.get("joinphrase") or ""))
    return "".join(parts).strip()


def _caa_images(mb: MusicBrainzClient, mbid: str) -> tuple[list[dict], bool]:
    data, status = _caa_release_json(mb, mbid)
    if status == "failed":
        return [], True
    if status == "miss" or not data:
        return [], False
    images = data.get("images") or []
    return [image for image in images if isinstance(image, dict)], False


def _pick_caa_images(images: list[dict]) -> list[dict]:
    fronts: list[dict] = []
    others: list[dict] = []
    for image in images:
        types = _image_types(image)
        if image.get("front") or "Front" in types:
            fronts.append(image)
        else:
            others.append(image)
    return fronts + others[:_PICKER_OTHER_IMAGES]


def _image_types(image: dict) -> list[str]:
    raw = image.get("types") or []
    types = [str(item).strip() for item in raw if str(item).strip()]
    if not types and image.get("front"):
        return ["Front"]
    return types


def _caa_candidate(release_id: str, image: dict, caption: dict) -> dict | None:
    image_id = image.get("id")
    if image_id is None or str(image_id).strip() == "":
        return None
    thumb = _caa_thumb_url(image)
    if not thumb:
        return None
    return _candidate(
        source="caa",
        thumb=thumb,
        types=_image_types(image) or ["Cover"],
        release=caption.get("release") or "",
        artist=caption.get("artist") or "",
        year=caption.get("year"),
        country=caption.get("country") or "",
        release_id=release_id,
        image_id=str(image_id),
    )


def _caa_thumb_url(image: dict) -> str | None:
    thumbs = image.get("thumbnails") or {}
    for key in ("250", "small", "500", "1200", "large"):
        url = _https_url(str(thumbs.get(key) or ""))
        if url and _allowed_image_url(url):
            return url
    url = _https_url(str(image.get("image") or ""))
    if url and _allowed_image_url(url):
        return url
    return None


def _caa_image_bytes(
    mb: MusicBrainzClient,
    release_id: str | None,
    image_id: str | int | None,
) -> tuple[bytes | None, str]:
    mbid = _clean_mbid(str(release_id or ""))
    if not mbid or image_id is None or str(image_id).strip() == "":
        return None, "invalid"
    data, status = _caa_release_json(mb, mbid)
    if status == "failed":
        return None, "failed"
    if status == "miss" or not data:
        return None, "missing"
    wanted = str(image_id)
    match = None
    for image in data.get("images") or []:
        if isinstance(image, dict) and str(image.get("id")) == wanted:
            match = image
            break
    if not match:
        return None, "missing"
    thumbs = match.get("thumbnails") or {}
    urls: list[str] = []
    for raw in (match.get("image"), thumbs.get("1200"), thumbs.get("large"), thumbs.get("500")):
        url = _https_url(str(raw or ""))
        if url and _allowed_image_url(url) and url not in urls:
            urls.append(url)
    network_failed = False
    for url in urls:
        fetched = _download_image(mb, url)
        if fetched is None:
            network_failed = True
            continue
        if not fetched:
            continue
        jpeg = _to_jpeg(fetched)
        if jpeg:
            return jpeg, "ok"
    return None, "failed" if network_failed else "missing"


def _caa_release_json(mb: MusicBrainzClient, mbid: str) -> tuple[dict | None, str]:
    mb.pace()
    req = urllib.request.Request(
        f"{_CAA_ROOT}/release/{mbid}",
        headers={"User-Agent": "Coda/1.0 (local; album_art.py)", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict):
                return data, "ok"
            return None, "failed"
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):
            return None, "miss"
        print(f"  [art] HTTP {exc.code}: {req.full_url}", file=sys.stderr)
        return None, "failed"
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        ConnectionError,
        OSError,
    ) as exc:
        print(f"  [art] request failed: {exc}", file=sys.stderr)
        return None, "failed"


def _https_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("http://"):
        return "https://" + url[7:]
    return url


def _allowed_image_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if host in _ALLOWED_IMAGE_HOSTS:
        return True
    return host.endswith(".archive.org")


def _ensure_locked(album_id: int, *, mb: MusicBrainzClient, force: bool) -> dict:
    jobs = album_art_jobs(album_id)
    if not jobs:
        return {"status": "missing", "path": None, "source": None}
    job = jobs[0]
    cache = art_path(album_id)
    sidecar = _sidecar_for_paths(job["paths"])
    if os.path.isfile(cache) and not _newer(sidecar, cache):
        set_album_cover(album_id, "present")
        return {"status": "present", "path": cache, "source": "cache"}
    if job.get("cover") == "missing" and not force and not sidecar:
        return {"status": "missing", "path": None, "source": None}

    image, source = _local_image(job["paths"], sidecar)
    if image is None:
        image, source, failed = _remote_image(job, mb=mb)
        if failed:
            print(
                f"  [art] {job['artist']} — {job['title']}: lookup failed",
                file=sys.stderr,
            )
            return {"status": "failed", "path": None, "source": None}
    if not image:
        set_album_cover(album_id, "missing")
        print(f"  [art] {job['artist']} — {job['title']}: none", file=sys.stderr)
        return {"status": "missing", "path": None, "source": None}

    try:
        _write_bytes(cache, image)
    except OSError as exc:
        print(f"  [art] could not write cache: {exc}", file=sys.stderr)
        return {"status": "failed", "path": None, "source": None}
    if source != "sidecar":
        _maybe_write_folder(job["paths"], image, sidecar)
    set_album_cover(album_id, "present")
    print(f"  [art] {job['artist']} — {job['title']}: {source}", file=sys.stderr)
    return {"status": "present", "path": cache, "source": source}


def _local_image(paths: list[str], sidecar: str | None) -> tuple[bytes | None, str | None]:
    if sidecar:
        jpeg = _to_jpeg(_read_file(sidecar))
        if jpeg:
            return jpeg, "sidecar"
    for path in paths:
        jpeg = _to_jpeg(_embedded_bytes(path))
        if jpeg:
            return jpeg, "embedded"
    return None, None


def _remote_image(job: dict, *, mb: MusicBrainzClient) -> tuple[bytes | None, str | None, bool]:
    """Return (jpeg, source, failed). failed means the network lookup did not finish."""
    for mbid in _release_mbids(job["paths"])[:3]:
        image, failed = _caa_release(mb, mbid, release_group_id=None)
        if image:
            return image, "musicbrainz", False
        if failed:
            return None, None, True
    soundtrack = _is_soundtrack(job["artist"], job["paths"])
    releases = _search_releases(mb, job["title"], job["artist"], soundtrack=soundtrack)
    if releases is None:
        return None, None, True
    for release in releases[:3]:
        image, failed = _caa_release(
            mb,
            str(release.get("id") or ""),
            release_group_id=(release.get("release-group") or {}).get("id"),
        )
        if image:
            return image, "musicbrainz", False
        if failed:
            return None, None, True
    return None, None, False


def _caa_release(
    mb: MusicBrainzClient,
    release_id: str,
    release_group_id: str | None,
) -> tuple[bytes | None, bool]:
    """Return (jpeg, failed). A 404 is a miss, not a failure."""
    if not _clean_mbid(release_id):
        return None, False
    image, status = _caa_front(mb, "release", release_id)
    if image:
        return image, False
    if status == "failed":
        return None, True
    group_id = _clean_mbid(str(release_group_id or ""))
    if not group_id:
        group_id, failed = _lookup_release_group(mb, release_id)
        if failed:
            return None, True
    if not group_id:
        return None, False
    image, status = _caa_front(mb, "release-group", group_id)
    return image, status == "failed"


def _caa_front(mb: MusicBrainzClient, kind: str, mbid: str) -> tuple[bytes | None, str]:
    """Return (jpeg, status) where status is ok, miss, or failed."""
    saw_miss = False
    for suffix in (f"{kind}/{mbid}/front-1200", f"{kind}/{mbid}/front"):
        fetched = _download_image(mb, f"{_CAA_ROOT}/{suffix}")
        if fetched is None:
            return None, "failed"
        if fetched == b"":
            saw_miss = True
            continue
        jpeg = _to_jpeg(fetched)
        if jpeg:
            return jpeg, "ok"
        saw_miss = True
    return None, "miss" if saw_miss else "failed"


def _download_image(mb: MusicBrainzClient, url: str) -> bytes | None:
    """Image bytes, b"" for a confirmed miss, or None when the request failed."""
    url = _https_url(url)
    if not _allowed_image_url(url):
        print(f"  [art] blocked url: {url}", file=sys.stderr)
        return None
    mb.pace()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Coda/1.0 (local; album_art.py)", "Accept": "image/*"},
    )
    try:
        with _IMAGE_OPENER.open(req, timeout=45) as resp:
            if not _allowed_image_url(resp.geturl()):
                print(f"  [art] blocked url: {resp.geturl()}", file=sys.stderr)
                return None
            data = _read_limited(resp)
            if data is None:
                return None
            ctype = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype and not ctype.startswith("image/"):
                return b""
            return data
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):
            return b""
        print(f"  [art] HTTP {exc.code}: {url}", file=sys.stderr)
        return None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        print(f"  [art] request failed: {exc}", file=sys.stderr)
        return None


def _lookup_release_group(mb: MusicBrainzClient, release_id: str) -> tuple[str | None, bool]:
    """Return (release-group id, failed). failed is a network or API error."""
    url = f"https://musicbrainz.org/ws/2/release/{release_id}?fmt=json"
    data = mb._get_json(url)
    if data is None:
        return None, True
    group = data.get("release-group") or {}
    return _clean_mbid(str(group.get("id") or "")), False


def _search_releases(
    mb: MusicBrainzClient,
    title: str,
    artist: str,
    *,
    soundtrack: bool,
    collect_all: bool = False,
) -> list[dict] | None:
    queries: list[str] = []
    for phrase in _title_phrases(title):
        if soundtrack:
            queries.append(f'release:"{phrase}" AND status:official AND secondarytype:soundtrack')
        if _usable_artist(artist):
            for variant in artist_query_variants(artist):
                artist_phrase = _lucene_phrase(variant)
                if artist_phrase:
                    queries.append(
                        f'release:"{phrase}" AND artist:"{artist_phrase}" AND status:official'
                    )
        queries.append(f'release:"{phrase}" AND status:official')

    found: list[dict] = []
    seen: set[str] = set()
    any_ok = False
    for query in queries:
        params = urllib.parse.urlencode({"query": query, "fmt": "json", "limit": "10"})
        data = mb._get_json(f"https://musicbrainz.org/ws/2/release/?{params}")
        if data is None:
            continue
        any_ok = True
        for release in data.get("releases") or []:
            if not isinstance(release, dict) or not _acceptable_release(release):
                continue
            release_id = str(release.get("id") or "")
            if not release_id or release_id in seen:
                continue
            seen.add(release_id)
            found.append(release)
        if found and not collect_all:
            break
        if collect_all and len(found) >= 25:
            break
    if not any_ok and not found:
        return None
    found.sort(key=lambda release: _rank_release(release, soundtrack=soundtrack), reverse=True)
    return found


def _acceptable_release(release: dict) -> bool:
    if int(release.get("score") or 0) < 80:
        return False
    if (release.get("status") or "").lower() == "bootleg":
        return False
    group = release.get("release-group") or {}
    secondary = {str(item).lower() for item in (group.get("secondary-types") or [])}
    if "bootleg" in secondary:
        return False
    return bool(_clean_mbid(str(release.get("id") or "")))


def _rank_release(release: dict, *, soundtrack: bool) -> tuple:
    group = release.get("release-group") or {}
    secondary = {str(item).lower() for item in (group.get("secondary-types") or [])}
    primary = (group.get("primary-type") or "").lower()
    status = (release.get("status") or "").lower()
    return (
        1 if status == "official" else 0,
        1 if soundtrack and "soundtrack" in secondary else 0,
        1 if primary == "album" else 0,
        int(release.get("score") or 0),
    )


def _release_mbids(paths: list[str]) -> list[str]:
    counts: Counter[str] = Counter()
    for path in paths:
        mbid = _read_release_mbid(path)
        if mbid:
            counts[mbid] += 1
    return [mbid for mbid, _count in counts.most_common()]


def _read_release_mbid(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, ID3NoHeaderError

            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                return None
            for frame in tags.getall("TXXX"):
                if (getattr(frame, "desc", "") or "").strip().lower() == "musicbrainz album id":
                    return _clean_mbid(str(frame))
        elif ext == ".flac":
            from mutagen.flac import FLAC

            values = FLAC(path).get("musicbrainz_albumid") or []
            if values:
                return _clean_mbid(str(values[0]))
    except Exception:
        return None
    return None


def _embedded_bytes(path: str) -> bytes | None:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, ID3NoHeaderError

            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                return None
            pics = list(tags.getall("APIC"))
            if not pics:
                return None
            pics.sort(key=lambda pic: (0 if getattr(pic, "type", None) == 3 else 1, -len(pic.data or b"")))
            return pics[0].data or None
        if ext == ".flac":
            from mutagen.flac import FLAC

            pics = list(FLAC(path).pictures or [])
            if not pics:
                return None
            pics.sort(key=lambda pic: (0 if pic.type == 3 else 1, -len(pic.data or b"")))
            return pics[0].data or None
    except Exception as exc:
        print(f"  [art] could not read embedded image: {os.path.basename(path)}: {exc}", file=sys.stderr)
    return None


def _sidecar_for_paths(paths: list[str]) -> str | None:
    seen: list[str] = []
    for path in paths:
        directory = os.path.dirname(os.path.abspath(path))
        if directory not in seen:
            seen.append(directory)
    for directory in seen:
        found = _find_sidecar(directory)
        if found:
            return found
    return None


def _find_sidecar(directory: str) -> str | None:
    if not _inside_music(directory):
        return None
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    by_lower = {name.lower(): name for name in names}
    for wanted in _SIDECAR_NAMES:
        actual = by_lower.get(wanted)
        if actual:
            path = os.path.join(directory, actual)
            if os.path.isfile(path):
                return path
    artwork = by_lower.get("artwork")
    if artwork:
        nested = os.path.join(directory, artwork)
        if os.path.isdir(nested):
            try:
                nested_names = {name.lower(): name for name in os.listdir(nested)}
            except OSError:
                return None
            for wanted in _SIDECAR_NAMES:
                actual = nested_names.get(wanted)
                if actual:
                    path = os.path.join(nested, actual)
                    if os.path.isfile(path):
                        return path
    return None


def _maybe_write_folder(
    paths: list[str],
    jpeg: bytes,
    sidecar: str | None,
    *,
    overwrite: bool = False,
) -> None:
    if sidecar and not overwrite:
        return
    directory = _exclusive_album_dir(paths)
    if not directory:
        return
    dest = os.path.join(directory, "folder.jpg")
    if os.path.exists(dest) and not overwrite:
        return
    try:
        _write_bytes(dest, jpeg)
    except OSError as exc:
        print(f"  [art] could not write {dest}: {exc}", file=sys.stderr)


def _exclusive_album_dir(paths: list[str]) -> str | None:
    counts = Counter(os.path.dirname(os.path.abspath(path)) for path in paths if path)
    if not counts:
        return None
    directory = counts.most_common(1)[0][0]
    music = os.path.abspath(MUSIC_DIR)
    if not _inside_music(directory) or directory == music:
        return None
    ours = {os.path.abspath(path) for path in paths}
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    for name in names:
        if os.path.splitext(name)[1].lower() not in _AUDIO_EXT:
            continue
        if os.path.abspath(os.path.join(directory, name)) not in ours:
            return None
    return directory


def _is_soundtrack(artist: str, paths: list[str]) -> bool:
    if (artist or "").casefold() in _SKIP_ARTISTS and "soundtrack" in (artist or "").casefold():
        return True
    for path in paths:
        shelf = collection_name(path)
        if shelf and "soundtrack" in shelf_label(shelf).lower():
            return True
    return False


def _usable_artist(artist: str) -> bool:
    return bool(artist) and artist.casefold() not in _SKIP_ARTISTS


def _title_phrases(title: str) -> list[str]:
    raw = _lucene_phrase(title)
    phrases = [raw] if raw else []
    stripped = _lucene_phrase(_BRACKET_RE.sub(" ", title or ""))
    if stripped and stripped.casefold() not in {phrase.casefold() for phrase in phrases}:
        phrases.append(stripped)
    return phrases


def _lucene_phrase(text: str) -> str:
    cleaned = _LUCENE_SPECIAL.sub(" ", normalize_mb_text(text or ""))
    return " ".join(cleaned.split())


def _clean_mbid(value: str) -> str | None:
    value = (value or "").strip().lower()
    if _MBID_RE.fullmatch(value):
        return value
    return None


def _inside_music(path: str) -> bool:
    music = os.path.abspath(MUSIC_DIR)
    target = os.path.abspath(path)
    try:
        return os.path.commonpath([music, target]) == music
    except ValueError:
        return False


def _newer(source: str | None, dest: str) -> bool:
    if not source or not os.path.isfile(source) or not os.path.isfile(dest):
        return False
    try:
        return os.path.getmtime(source) > os.path.getmtime(dest) + 1
    except OSError:
        return False


def _read_file(path: str) -> bytes | None:
    try:
        if os.path.getsize(path) > _MAX_IMAGE_BYTES:
            return None
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _read_limited(resp) -> bytes | None:
    chunks: list[bytes] = []
    total = 0
    while True:
        block = resp.read(65536)
        if not block:
            break
        total += len(block)
        if total > _MAX_IMAGE_BYTES:
            return None
        chunks.append(block)
    return b"".join(chunks)


def _write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)


def _to_jpeg(data: bytes | None) -> bytes | None:
    if not data or len(data) < 32:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return data
    try:
        from PIL import Image
    except ImportError:
        print("  [art] Pillow is not installed; only JPEG artwork can be saved", file=sys.stderr)
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.mode != "RGB":
                image = image.convert("RGB")
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=90)
            return out.getvalue()
    except Exception:
        return None
