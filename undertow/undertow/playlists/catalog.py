"""Provider-independent playlist layer: catalog groups, charts, library matching, bulk
download of missing tracks, and followed playlists kept current by a daily sync."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException

from .. import config, library, state
from ..deezer import find_track
from ..jobs import JOBS, active_tracks, spawn
from ..refs import parse_ref, split_ref
from ..util import norm
from . import deezer as dzp
from . import lastfm, spotify

log = logging.getLogger("undertow.playlists")

GROUP_TITLES = {"added": "Added by you", "charts": "Charts"}
_cache: dict[str, tuple[float, dict]] = {}


# ------------------------------------------------------------------ fetching

def provider_enabled(provider: str) -> bool:
    s = config.get()
    if provider == "lastfm":
        return lastfm.usable()
    return bool(getattr(s.playlists.providers, provider, False))


async def fetch(ref: str, fresh: bool = False) -> dict:
    """{id, provider, name, cover, tracks:[{title, artists, duration, deezer_id?}]}, cached."""
    provider, pid = split_ref(ref)
    if not provider_enabled(provider):
        raise HTTPException(404, f"provider {provider} is disabled")
    hit = _cache.get(ref)
    if hit and not fresh and time.time() - hit[0] < config.get().playlists.cache_ttl_hours * 3600:
        return hit[1]
    try:
        if provider == "spotify":
            d = await spotify.fetch(pid)
        elif provider == "deezer":
            d = await dzp.fetch(pid)
        elif provider == "lastfm" and pid.startswith("geo:"):
            d = await lastfm.fetch_geo(pid[4:])
        else:
            raise HTTPException(400, f"unsupported playlist reference {ref}")
    except (spotify.NotFound, dzp.NotFound, lastfm.NotFound) as e:
        raise HTTPException(404, str(e)) from None
    d = {"id": ref, "provider": provider, **d}
    _cache[ref] = (time.time(), d)
    return d


def _follow_info(ref: str) -> dict:
    f = load_follows().get(ref)
    return {"followed": f is not None, "auto_download": bool(f and f.get("auto_download"))}


async def with_library(ref: str, fresh: bool = False) -> dict:
    d = await fetch(ref, fresh)
    lib = await asyncio.to_thread(library.index)
    tracks = [{**t, "artist": ", ".join(t["artists"]), "song_id": library.match(t, lib)} for t in d["tracks"]]
    return {**d, "tracks": tracks, "in_library": sum(1 for t in tracks if t["song_id"]), **_follow_info(ref)}


# ------------------------------------------------------------------ catalog and charts

def chart_country(requested: str | None) -> str | None:
    c = config.get().playlists.chart_country
    c = (requested or "") if c == "auto" else c
    c = c.strip().upper()
    return c if len(c) == 2 and c.isalpha() else None


def chart_refs(country: str | None) -> list[str]:
    s = config.get().playlists
    local, glob = [], []
    if s.providers.spotify:
        if country in spotify.TOP50:
            local.append(f"spotify:{spotify.TOP50[country]}")
        glob += [f"spotify:{spotify.TOP50_GLOBAL}", f"spotify:{spotify.TODAYS_TOP_HITS}"]
    if s.providers.deezer:
        if country in dzp.TOP:
            local.append(f"deezer:{dzp.TOP[country]}")
        glob.append(f"deezer:{dzp.TOP_WORLDWIDE}")
    if lastfm.usable() and country in lastfm.COUNTRIES:
        local.append(f"lastfm:geo:{country}")
    return local + (glob if s.include_global_charts else [])


def groups(country: str | None) -> list[tuple[str, str, list[str]]]:
    cat = config.get().playlists.catalog
    added = next((g for g in cat if g.key == "added"), None)
    out = [("added", added.title if added else GROUP_TITLES["added"], added.playlists if added else [])]
    out.append(("charts", GROUP_TITLES["charts"], chart_refs(country)))
    out += [(g.key, g.title, g.playlists) for g in cat if g.key != "added"]
    return out


async def entries(country: str | None, group: str | None = None, provider: str | None = None) -> list[dict]:
    country = chart_country(country)
    todo = [(k, t, r) for k, t, refs in groups(country) if group in (None, k) for r in refs
            if provider_enabled(split_ref(r)[0]) and (provider is None or split_ref(r)[0] == provider)]
    sem = asyncio.Semaphore(6)
    follows = load_follows()

    async def one(key, title, ref):
        async with sem:
            try:
                d = await fetch(ref)
            except Exception as e:  # noqa: BLE001
                log.info("playlist %s unavailable: %s", ref, getattr(e, "detail", e))
                return None
            f = follows.get(ref)
            return {"id": ref, "provider": d["provider"], "group": key, "group_title": title, "name": d["name"],
                    "cover": d["cover"], "count": len(d["tracks"]), "followed": f is not None,
                    "auto_download": bool(f and f.get("auto_download"))}
    res = await asyncio.gather(*(one(*x) for x in todo))
    seen, out = set(), []
    for x in res:
        if x and (x["group"], x["id"]) not in seen:
            seen.add((x["group"], x["id"]))
            out.append(x)
    return out


SHORT_LINK_HOSTS = ("link.deezer.com", "deezer.page.link")


def _https_host(url: str) -> str | None:
    """Lowercase hostname of a plain https URL (no credentials, default port), else None."""
    try:
        u = urlsplit(url)
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
            return None
        return (u.hostname or "").lower().rstrip(".") or None
    except ValueError:
        return None


def is_short_link(url: str) -> bool:
    return _https_host(url) in SHORT_LINK_HOSTS


def is_deezer_url(url: str) -> bool:
    h = _https_host(url)
    return bool(h) and (h == "deezer.com" or h.endswith(".deezer.com"))


async def _resolve_short_link(url: str) -> str:
    """Follow a Deezer short link by hand: every hop must stay on a Deezer host, nothing else is fetched."""
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            for _ in range(5):
                if not is_short_link(url):
                    try:
                        parse_ref(url)
                        return url              # reached the playlist page: no need to fetch it
                    except ValueError:
                        pass
                r = await c.get(url)
                if not r.is_redirect or not r.headers.get("location"):
                    return url
                nxt = urljoin(url, r.headers["location"])
                if not (is_short_link(nxt) or is_deezer_url(nxt)):
                    raise HTTPException(400, "the Deezer link does not lead to deezer.com")
                url = nxt
    except httpx.HTTPError as e:
        raise HTTPException(400, f"could not resolve the Deezer link: {e}") from None
    return url


async def resolve_input(s: str) -> str:
    """Pasted URL or reference -> canonical ref; follows Deezer short links."""
    s = (s or "").strip()
    if is_short_link(s):
        s = await _resolve_short_link(s)
    try:
        return parse_ref(s)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


_cfg_lock = threading.Lock()


async def add(url: str, provider: str | None = None) -> dict:
    ref = await resolve_input(url)
    if provider and not ref.startswith(provider + ":"):
        raise HTTPException(400, f"not a {provider} playlist")
    d = await fetch(ref)
    with _cfg_lock:
        s = config.get().model_copy(deep=True)
        known = {r for _, _, refs in groups(None) for r in refs} | set(chart_refs(None))
        cat = s.playlists.catalog
        added = next((g for g in cat if g.key == "added"), None)
        if added is None:
            added = config.PlaylistGroup(key="added", title=GROUP_TITLES["added"], playlists=[])
            cat.insert(0, added)
        if ref not in known and ref not in added.playlists:
            added.playlists.insert(0, ref)
            config.save(s)
    return {"id": ref, "name": d["name"]}


def remove(ref: str) -> bool:
    with _cfg_lock:
        s = config.get().model_copy(deep=True)
        added = next((g for g in s.playlists.catalog if g.key == "added"), None)
        if not added or ref not in added.playlists:
            return False
        added.playlists.remove(ref)
        config.save(s)
        return True


# ------------------------------------------------------------------ bulk download of missing tracks

BULK: dict[str, dict] = {}


def _empty() -> dict:
    return {"running": False, "total": 0, "done": 0, "queued": 0, "not_found": 0}


async def _download_missing(ref: str, missing: list[tuple[int, dict]]):
    from ..downloads.pipeline import DownloadReq, create
    st = BULK[ref]
    try:
        for i, t in missing:
            # YouTube and Soulseek do not like bursts
            while active_tracks() >= config.get().downloads.max_concurrent_tracks:
                await asyncio.sleep(5)
            st["items"][i] = "searching"
            dzid = t.get("deezer_id") or await find_track(t)
            if dzid:
                try:
                    job = await create(DownloadReq(mode="track", deezer_id=dzid))
                    st["items"][i] = job["id"]
                    st["queued"] += 1
                except Exception:  # noqa: BLE001
                    st["items"][i] = "not_found"
                    st["not_found"] += 1
            else:
                st["items"][i] = "not_found"
                st["not_found"] += 1
            st["done"] += 1
    finally:
        st["running"] = False


def view(st: dict) -> dict:
    """Per-track state (index in the playlist) and overall progress 0-100."""
    tracks, total = [], 0.0
    for i, ref in st.get("items", {}).items():
        job = JOBS.get(ref)
        if job:
            state_ = {"upgrading": "done"}.get(job["state"], job["state"])
            pct = 100.0 if state_ in ("done", "failed") else (job.get("progress") or 0.0)
            if state_ in ("done", "failed"):
                st.setdefault("final", {})[i] = state_
        elif ref not in ("waiting", "searching", "not_found"):
            # a finished job already pruned from memory: last state seen, else assume it went well
            state_, pct = st.get("final", {}).get(i, "done"), 100.0
        else:
            state_ = ref  # waiting / searching / not_found
            pct = 100.0 if ref == "not_found" else 0.0
        total += pct
        tracks.append({"index": i, "state": state_, "progress": round(pct, 1)})
    n = len(tracks)
    active = st["running"] or any(t["state"] in ("waiting", "searching", "queued", "downloading") for t in tracks)
    return {k: v for k, v in st.items() if k not in ("items", "final")} | {
        "active": active, "progress": round(total / n, 1) if n else 0.0, "tracks": tracks,
        "downloaded": sum(1 for t in tracks if t["state"] == "done"),
        "failed": sum(1 for t in tracks if t["state"] in ("failed", "not_found"))}


async def start_bulk(ref: str, fresh: bool = False) -> dict:
    from ..downloads.pipeline import track_sources
    if BULK.get(ref, {}).get("running"):
        return view(BULK[ref])
    if not track_sources():
        raise HTTPException(503, "No download source is enabled for tracks")
    if not config.get().metadata.deezer_enabled:
        raise HTTPException(503, "Deezer metadata is disabled: downloads need it")
    d = await with_library(ref, fresh)
    missing = [(i, t) for i, t in enumerate(d["tracks"]) if not t["song_id"]]
    BULK[ref] = {"running": bool(missing), "total": len(missing), "done": 0, "queued": 0, "not_found": 0,
                 "items": {i: "waiting" for i, _ in missing}}
    if missing:
        spawn(_download_missing(ref, missing))
    return view(BULK[ref])


def bulk_state(ref: str) -> dict:
    st = BULK.get(ref)
    return view(st) if st else view(_empty())


# ------------------------------------------------------------------ followed playlists (runtime state, not config)

_follow_lock = threading.Lock()


def _follows_file():
    return config.DATA / "follows.json"


def load_follows() -> dict:
    try:
        return json.loads(_follows_file().read_text())
    except (OSError, ValueError):
        return {}


def _save_follows(d: dict):
    config.DATA.mkdir(parents=True, exist_ok=True)
    tmp = config.DATA / f"follows.{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    tmp.replace(_follows_file())


def _key(t: dict) -> str:
    return f"{norm(t['title'])}|{norm(t['artists'][0] if t['artists'] else '')}"


def _public(ref: str, f: dict) -> dict:
    return {"id": ref, "provider": split_ref(ref)[0], **{k: f.get(k) for k in (
        "name", "cover", "auto_download", "followed_at", "last_sync", "last_new_tracks", "in_library", "count")}}


async def follow(ref: str, auto_download: bool) -> dict:
    d = await with_library(ref)
    with _follow_lock:
        fs = load_follows()
        f = fs.get(ref) or {"followed_at": int(time.time()), "last_sync": None, "last_new_tracks": 0,
                            "known": [_key(t) for t in d["tracks"]]}
        f.update(name=d["name"], cover=d["cover"], auto_download=bool(auto_download),
                 count=len(d["tracks"]), in_library=d["in_library"])
        fs[ref] = f
        _save_follows(fs)
    if auto_download:
        try:
            await start_bulk(ref)
        except HTTPException as e:
            log.info("follow %s: auto-download not started: %s", ref, e.detail)
    return _public(ref, f)


def unfollow(ref: str) -> bool:
    with _follow_lock:
        fs = load_follows()
        if fs.pop(ref, None) is None:
            return False
        _save_follows(fs)
        return True


def list_follows() -> list[dict]:
    return [_public(r, f) for r, f in sorted(load_follows().items(), key=lambda x: -(x[1].get("followed_at") or 0))]


SYNC: dict = {"running": False}


async def sync_all() -> dict:
    """Refetch every followed playlist (bypassing the cache), count new tracks, queue downloads if asked."""
    if SYNC.get("running"):
        return dict(SYNC)
    SYNC.clear()
    SYNC.update(running=True, started=int(time.time()), playlists=0, new_tracks=0, queued_bulk=0, errors=0)
    try:
        for ref in list(load_follows()):
            try:
                d = await with_library(ref, fresh=True)
            except Exception as e:  # noqa: BLE001
                SYNC["errors"] += 1
                log.warning("follow sync %s: %s", ref, getattr(e, "detail", e))
                continue
            keys = [_key(t) for t in d["tracks"]]
            with _follow_lock:
                fs = load_follows()
                f = fs.get(ref)
                if f is None:
                    continue
                known = set(f.get("known") or [])
                new = [k for k in keys if k not in known]
                f.update(name=d["name"], cover=d["cover"], count=len(keys), in_library=d["in_library"],
                         last_sync=int(time.time()), last_new_tracks=len(new), known=sorted(known | set(keys))[-5000:])
                _save_follows(fs)
                auto = f.get("auto_download")
            SYNC["playlists"] += 1
            SYNC["new_tracks"] += len(new)
            if auto and d["in_library"] < len(keys):
                try:
                    await start_bulk(ref)
                    SYNC["queued_bulk"] += 1
                except HTTPException as e:
                    log.info("follow sync %s: auto-download skipped: %s", ref, e.detail)
    finally:
        SYNC["running"] = False
        SYNC["finished"] = int(time.time())
        state.put("follows_last_sync", {k: v for k, v in SYNC.items() if k != "running"})
    return dict(SYNC)
