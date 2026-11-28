"""Download requests: create the job, then run the track or album pipeline.

Track: YouTube Music (fast, lossy) if enabled -> lyrics -> in the background Soulseek looks for
FLAC/320 and replaces the file. If YouTube is disabled or finds nothing, Soulseek is tried
directly. Album: Lidarr.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel

from .. import config, lyrics
from ..deezer import cover, dz
from ..jobs import find_active, guard, new_job, spawn, update
from ..util import existing_audio, safe, withext
from . import lidarr, slskd, youtube
from .tagging import fetch_cover, tag

log = logging.getLogger("undertow.pipeline")


class DownloadReq(BaseModel):
    mode: str  # "track" | "album"
    deezer_id: int


def singles_stem(meta: dict) -> Path:
    lib = config.get().library
    vals = {"artist": safe(meta["artist"]), "title": safe(meta["title"]), "album": safe(meta.get("album") or ""),
            "album_artist": safe(meta.get("album_artist") or meta["artist"]),
            "year": safe((meta.get("date") or "")[:4]), "track": str(meta.get("track") or "")}
    rel = lib.singles_template.format(**vals)
    parts = [safe(p) for p in rel.split("/") if p.strip()]
    return Path(lib.music_dir) / lib.singles_subdir / Path(*parts)


def track_sources() -> list[str]:
    d = config.get().downloads
    out = []
    if d.youtube.enabled:
        out.append("youtube")
    if slskd.usable():
        out.append("slskd")
    return out


async def create(req: DownloadReq) -> dict:
    if req.mode == "track":
        t = await dz(f"/track/{req.deezer_id}")
        meta = {
            "title": t["title"], "artist": t["artist"]["name"], "album": t["album"]["title"],
            "album_artist": t["artist"]["name"], "duration": t["duration"],
            "track": t.get("track_position"), "disc": t.get("disk_number"),
            "date": t.get("release_date") or t["album"].get("release_date"),
            "isrc": t.get("isrc"), "cover": cover(t["album"]),
        }
        runner = run_track
    elif req.mode == "album":
        a = await dz(f"/album/{req.deezer_id}")
        meta = {"title": a["title"], "artist": a["artist"]["name"], "tracks": a.get("nb_tracks"),
                "date": a.get("release_date"), "upc": a.get("upc"), "cover": a.get("cover_xl")}
        runner = lidarr.run_album
    else:
        raise HTTPException(400, "mode must be track or album")

    dup = find_active(req.mode, req.deezer_id)
    if dup:
        return dup
    job = new_job(req.mode, req.deezer_id, meta)
    spawn(guard(runner, job, meta))
    return job


async def run_track(job: dict, meta: dict):
    stem = singles_stem(meta)
    existing = existing_audio(stem)
    if existing:
        update(job, state="done", code="done_existing", path=str(existing), quality=existing.suffix[1:], progress=100)
        return
    sources = track_sources()
    if not sources:
        update(job, state="failed", code="failed_no_source",
               detail="No download source is enabled for tracks (enable YouTube or Soulseek in settings)")
        return
    cover_data = await fetch_cover(meta.get("cover"))
    upgrade = "slskd" in sources and config.get().downloads.slskd.upgrade_after_youtube

    path = None
    if "youtube" in sources:
        update(job, state="searching", code="yt_searching")
        vid = await asyncio.to_thread(youtube.pick, meta)
        if vid:
            update(job, state="downloading", code="yt_downloading", detail="YouTube Music")
            path = await asyncio.to_thread(youtube.download, vid, stem, job)
            await asyncio.to_thread(tag, path, meta, cover_data)
            await lyrics.for_track(job, path, meta)
            update(job, state="upgrading" if upgrade else "done", path=str(path), progress=None if upgrade else 100,
                   quality=f"{path.suffix[1:]} (YouTube)", code="slskd_upgrade_searching" if upgrade else "done")

    if path is not None and not upgrade:
        return
    if "slskd" not in sources:
        update(job, state="failed", code="failed_not_found", detail="Not found on YouTube Music")
        return
    if path is None:
        update(job, state="searching", code="slskd_searching")
    try:
        better = await slskd.fetch(meta, job)
    except Exception:  # noqa: BLE001  slskd down or odd answer: keep YouTube
        log.exception("slskd %s - %s", meta["artist"], meta["title"])
        better = None
    if better:
        final = withext(stem, better.suffix.lower())
        final.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.move, str(better), final)
        await asyncio.to_thread(tag, final, meta, cover_data)
        if path and path != final and path.exists():
            path.unlink()
        if path is None:
            await lyrics.for_track(job, final, meta)
        update(job, state="done", code="done", path=str(final), quality=final.suffix[1:] + " (Soulseek)", detail="", progress=100)
    elif path:
        update(job, state="done", code="done_youtube_kept", progress=100)
    else:
        where = " or ".join({"youtube": "YouTube Music", "slskd": "Soulseek"}[s] for s in sources)
        update(job, state="failed", code="failed_not_found", detail=f"Not found on {where}")
