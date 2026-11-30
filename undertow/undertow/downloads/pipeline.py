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


# (mode, deezer_id) -> [lock, users]: requests for the same item go through create one at a time,
# so the second one finds the job made by the first instead of starting a duplicate
_creating: dict[tuple[str, int], list] = {}


async def create(req: DownloadReq) -> dict:
    key = (req.mode, req.deezer_id)
    entry = _creating.setdefault(key, [asyncio.Lock(), 0])   # reserved before the first await
    entry[1] += 1
    try:
        async with entry[0]:
            return await _create(req)
    finally:
        entry[1] -= 1
        if not entry[1]:
            _creating.pop(key, None)


async def _create(req: DownloadReq) -> dict:
    dup = find_active(req.mode, req.deezer_id)
    if dup:
        return dup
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
    yt_error = None
    if "youtube" in sources:
        update(job, state="searching", code="yt_searching")
        try:
            vid = await asyncio.to_thread(youtube.pick, meta)
            if vid:
                update(job, state="downloading", code="yt_downloading", detail="YouTube Music")
                path = await asyncio.to_thread(youtube.download, vid, stem, job)
        except Exception as e:  # noqa: BLE001  bot check, unavailable video...: Soulseek may still have it
            log.warning("youtube %s - %s: %s", meta["artist"], meta["title"], e)
            yt_error, path = e, None
        if path is not None:
            await _finish_file(job, path, meta, cover_data, with_lyrics=True)
            update(job, state="upgrading" if upgrade else "done", path=str(path), progress=None if upgrade else 100,
                   quality=f"{path.suffix[1:]} (YouTube)", code="slskd_upgrade_searching" if upgrade else "done")

    if path is not None and not upgrade:
        return
    if "slskd" not in sources:
        if yt_error:
            raise yt_error      # the job fails with the real reason instead of "not found"
        update(job, state="failed", code="failed_not_found", detail="Not found on YouTube Music")
        return
    if path is None:
        update(job, state="searching", code="slskd_searching")
    final = None
    try:
        better = await slskd.fetch(meta, job)
        if better:
            final = withext(stem, better.suffix.lower())
            final.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.move, str(better), final)
    except Exception:  # noqa: BLE001  slskd down, odd answer or failed move: keep YouTube
        log.exception("slskd %s - %s", meta["artist"], meta["title"])
        final = None
    if final:
        await _finish_file(job, final, meta, cover_data, with_lyrics=path is None)
        if path and path != final and path.exists():
            path.unlink(missing_ok=True)
        update(job, state="done", code="done", path=str(final), quality=final.suffix[1:] + " (Soulseek)", detail="", progress=100)
    elif path:
        update(job, state="done", code="done_youtube_kept", progress=100)
    elif yt_error:
        raise yt_error
    else:
        where = " or ".join({"youtube": "YouTube Music", "slskd": "Soulseek"}[s] for s in sources)
        update(job, state="failed", code="failed_not_found", detail=f"Not found on {where}")


async def _finish_file(job: dict, path: Path, meta: dict, cover_data: bytes | None, with_lyrics: bool):
    """Tags and lyrics for a file already in the library: a failure here is a warning, not a failed job."""
    try:
        await asyncio.to_thread(tag, path, meta, cover_data)
    except Exception as e:  # noqa: BLE001
        log.warning("tag %s: %s", path.name, e)
    if with_lyrics:
        try:
            await lyrics.for_track(job, path, meta)
        except Exception as e:  # noqa: BLE001
            log.warning("lyrics %s: %s", path.name, e)
