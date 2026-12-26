"""Albums via Lidarr: MusicBrainz lookup, monitored add + AlbumSearch, then follow the queue."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

import httpx

from .. import config, lyrics
from ..jobs import progress, spawn_job, update
from ..util import tokens_match

log = logging.getLogger("undertow.lidarr")


def usable() -> bool:
    s = config.get().downloads.lidarr
    return s.enabled and bool(s.url) and bool(s.api_key)


def _client() -> httpx.AsyncClient:
    s = config.get().downloads.lidarr
    return httpx.AsyncClient(base_url=f"{s.url.rstrip('/')}/api/v1", headers={"X-Api-Key": s.api_key}, timeout=60)


def local_path(p: str) -> Path:
    for m in sorted(config.get().downloads.lidarr.path_mapping, key=lambda m: -len(m.lidarr_path)):
        lp = m.lidarr_path.rstrip("/")
        if lp and (p == lp or p.startswith(lp + "/")):
            return Path(m.local_path) / p[len(lp):].lstrip("/")
    return Path(p)


async def run_album(job: dict, meta: dict):
    s = config.get().downloads.lidarr
    if not usable():
        update(job, state="failed", code="failed_no_source", detail="Lidarr is not enabled or not configured: albums cannot be downloaded")
        return
    async with _client() as c:
        update(job, state="searching", code="lidarr_lookup")
        res = (await c.get("/album/lookup", params={"term": f"{meta['artist']} {meta['title']}"})).json()
        pick = None
        for a in res:
            if tokens_match(meta["artist"], a.get("artist", {}).get("artistName", ""), 0.6) and \
               tokens_match(meta["title"], a.get("title", ""), 0.7):
                pick = a
                break
        if not pick:
            update(job, state="failed", code="failed_not_found", detail="Album not found on MusicBrainz")
            return

        if pick.get("id"):  # already in Lidarr
            await c.put("/album/monitor", json={"albumIds": [pick["id"]], "monitored": True})
            await c.post("/command", json={"name": "AlbumSearch", "albumIds": [pick["id"]]})
            update(job, state="downloading", code="lidarr_searching", progress=None, album_id=pick["id"])
            spawn_job(watch, job, pick["id"])
            return

        artists = (await c.get("/artist")).json()
        existing = next((x for x in artists if x["foreignArtistId"] == pick["artist"]["foreignArtistId"]), None)

        if existing:
            # the album exists but lookup did not link it: refresh the artist and find it by foreignAlbumId
            await c.post("/command", json={"name": "RefreshArtist", "artistId": existing["id"]})
            await asyncio.sleep(20)
            albums = (await c.get("/album", params={"artistId": existing["id"]})).json()
            al = next((x for x in albums if x["foreignAlbumId"] == pick["foreignAlbumId"]), None)
            if not al:
                raise RuntimeError("album not present in the artist's metadata")
            await c.put("/album/monitor", json={"albumIds": [al["id"]], "monitored": True})
            await c.post("/command", json={"name": "AlbumSearch", "albumIds": [al["id"]]})
            album_id = al["id"]
        else:
            ref = artists[0] if artists else None
            root = s.root_folder
            if not root:
                roots = (await c.get("/rootfolder")).json()
                root = roots[0]["path"] if roots else (ref["rootFolderPath"] if ref else None)
            qp = s.quality_profile_id or (ref["qualityProfileId"] if ref else 0)
            mp = s.metadata_profile_id or (ref["metadataProfileId"] if ref else 0)
            if not qp:
                qps = (await c.get("/qualityprofile")).json()
                qp = qps[0]["id"] if qps else 0
            if not mp:
                mps = (await c.get("/metadataprofile")).json()
                mp = mps[0]["id"] if mps else 0
            if not (root and qp and mp):
                raise RuntimeError("Lidarr has no root folder or profiles: set them in Lidarr or in settings")
            artist = dict(pick["artist"])
            artist.update(qualityProfileId=qp, metadataProfileId=mp, rootFolderPath=root, monitored=True,
                          monitorNewItems="none", addOptions={"monitor": "none", "searchForMissingAlbums": False})
            body = dict(pick)
            body.update(monitored=True, artist=artist, addOptions={"searchForNewAlbum": True})
            r = await c.post("/album", json=body)
            if r.status_code >= 400:
                raise RuntimeError(f"Lidarr: {r.status_code} {r.text[:200]}")
            album_id = r.json().get("id")
        if not album_id:
            raise RuntimeError("Lidarr did not return the album id")
        update(job, state="downloading", code="lidarr_searching", progress=None, album_id=album_id)
        spawn_job(watch, job, album_id)


async def watch(job: dict, album_id: int):
    """Follow the album in Lidarr: download queue (percentage), import, files in the library."""
    start = job.get("created") or time.time()
    async with _client() as c:
        while time.time() - start < config.get().downloads.lidarr.give_up_hours * 3600:
            await asyncio.sleep(15)
            try:
                q = (await c.get("/queue/details", params={"albumIds": album_id})).json()
                if not isinstance(q, list):
                    continue
            except Exception:  # noqa: BLE001
                continue
            if q:
                size = sum(x.get("size") or 0 for x in q)
                left = sum(x.get("sizeleft") or 0 for x in q)
                states = {x.get("trackedDownloadState", "") for x in q}
                if "importPending" in states or "importing" in states:
                    progress(job, 100, code="lidarr_importing")
                elif "importFailed" in states or "importBlocked" in states:
                    progress(job, 100, code="lidarr_import_blocked")
                else:
                    client = q[0].get("downloadClient") or q[0].get("protocol") or ""
                    progress(job, (size - left) * 100 / size if size else None,
                             f"Downloading with {client}".strip() if client else None, code="lidarr_downloading")
                continue
            try:
                a = (await c.get(f"/album/{album_id}")).json()
            except Exception:  # noqa: BLE001
                continue
            stats = a.get("statistics") or {}
            if stats.get("trackFileCount", 0) > 0 and stats.get("percentOfTracks", 0) >= 99:
                await _album_lyrics(c, job, album_id)
                update(job, state="done", code="done", detail="In the library", progress=100, quality="Lidarr")
                return
            if time.time() - start > 30 * 60:
                progress(job, None, code="lidarr_waiting_source")
        update(job, state="failed", code="failed_lidarr_timeout",
               detail=f"Lidarr did not get the album in {config.get().downloads.lidarr.give_up_hours} hours")


async def stop(album_id: int):
    """Give up on an album: Lidarr stops looking for it and drops what it was downloading."""
    async with _client() as c:
        # first, so Lidarr does not start another download in place of the removed one
        (await c.put("/album/monitor", json={"albumIds": [album_id], "monitored": False})).raise_for_status()
        r = await c.get("/queue/details", params={"albumIds": album_id})
        r.raise_for_status()
        for x in r.json():
            d = await c.delete(f"/queue/{x['id']}", params={"removeFromClient": "true", "blocklist": "false"})
            if d.status_code != 404:    # already gone: several tracks can share one download
                d.raise_for_status()


async def _album_lyrics(c: httpx.AsyncClient, job: dict, album_id: int):
    if not config.get().lyrics.enabled:
        return
    try:
        files = (await c.get("/trackfile", params={"albumId": album_id})).json()
    except Exception:  # noqa: BLE001
        log.warning("lidarr: could not list the album files for lyrics")
        return
    paths = [local_path(f["path"]) for f in files if isinstance(f, dict) and f.get("path")]
    await lyrics.for_files(job, paths)


async def test() -> tuple[bool, str]:
    s = config.get().downloads.lidarr
    if not s.url:
        return False, "URL not set"
    async with httpx.AsyncClient(timeout=10, headers={"X-Api-Key": s.api_key}) as c:
        r = await c.get(f"{s.url.rstrip('/')}/api/v1/system/status")
        if r.status_code == 401:
            return False, "API key rejected (401)"
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        ver = r.json().get("version", "?")
        roots = (await c.get(f"{s.url.rstrip('/')}/api/v1/rootfolder")).json()
    return True, f"Lidarr {ver}, root folders: {', '.join(x.get('path', '?') for x in roots) or 'none'}"
