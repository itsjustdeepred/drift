"""Undertow HTTP API (FastAPI app) and the daily scheduler."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import NAME, VERSION, config, jobs, library, lyrics, mixes, state, waves
from .deezer import cover, dz
from .downloads import lidarr, pipeline, youtube
from .playlists import catalog
from .settings_api import auth
from .settings_api import router as settings_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# httpx logs every request URL at INFO: that would write API keys passed as query parameters to the log
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("undertow")


@config.on_change
def _apply_log_level(s: config.Settings):
    logging.getLogger().setLevel(s.server.log_level)


# ------------------------------------------------------------------ scheduler

def _due(key: str, hour: int, now: datetime) -> bool:
    """True once per day, during the configured hour."""
    if now.hour != hour:
        return False
    return state.load().get(f"sched_{key}") != now.date().isoformat()


def _mark(key: str, now: datetime):
    state.put(f"sched_{key}", now.date().isoformat())


async def scheduler():
    """Checks every minute; hour changes in settings apply immediately (container local time, TZ)."""
    while True:
        await asyncio.sleep(60)
        try:
            s = config.get()
            now = datetime.now().astimezone()
            if s.playlists.follow_sync_enabled and _due("follows", s.playlists.follow_sync_hour, now):
                _mark("follows", now)
                await catalog.sync_all()
            if s.mixes.enabled and _due("mixes", s.mixes.rebuild_hour, now):
                _mark("mixes", now)
                await asyncio.to_thread(mixes.build_all)
            if s.lyrics.enabled and s.lyrics.backfill_enabled and _due("lyrics", s.lyrics.backfill_hour, now):
                _mark("lyrics", now)
                jobs.spawn(asyncio.to_thread(lyrics.backfill))
            # the server can stay up for weeks, longer than yt-dlp keeps working with YouTube
            if s.downloads.youtube.enabled and s.downloads.youtube.auto_update and _due("ytdlp", 4, now):
                _mark("ytdlp", now)
                jobs.spawn(asyncio.to_thread(youtube.self_update))
        except Exception:  # noqa: BLE001
            log.exception("scheduler")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    s = config.get()
    if not config.TOKEN:
        log.error("UNDERTOW_TOKEN is not set: every API call will be refused")
    if s.downloads.youtube.enabled and s.downloads.youtube.auto_update:
        jobs.spawn(asyncio.to_thread(youtube.self_update))
    for d in config.DATA.glob("yt-*"):      # downloads cut off by the last stop
        shutil.rmtree(d, ignore_errors=True)
    for j in jobs.load():
        jobs.spawn_job(lidarr.watch, j, j["album_id"])
    jobs.spawn(scheduler())
    log.info("%s %s ready, data in %s", NAME, VERSION, config.DATA)
    yield


app = FastAPI(title=NAME, version=VERSION, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(settings_router)


@app.middleware("http")
async def cors(request: Request, call_next):
    origin = request.headers.get("origin")
    allowed = config.get().server.cors_origins
    ok = origin and allowed and ("*" in allowed or origin in allowed)
    if ok and request.method == "OPTIONS":
        resp = Response(status_code=204)
    else:
        resp = await call_next(request)
    if ok:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        resp.headers["Vary"] = "Origin"
    return resp


@app.exception_handler(library.LibraryUnavailable)
async def _lib_unavailable(_req, e: library.LibraryUnavailable):
    return JSONResponse({"detail": str(e)}, status_code=503)


# ------------------------------------------------------------------ basics

@app.get("/health")
async def health():
    return {"ok": True, "name": NAME, "version": VERSION}


@app.get("/search", dependencies=[Depends(auth)])
async def search(q: str, limit: int = 15):
    tr, al = await asyncio.gather(dz("/search", q=q, limit=limit), dz("/search/album", q=q, limit=8))
    tracks = [{
        "deezer_id": t["id"], "title": t["title"], "artist": t["artist"]["name"],
        "album": t["album"]["title"], "album_id": t["album"]["id"], "duration": t["duration"],
        "cover": cover(t["album"]),
    } for t in tr.get("data", [])]
    albums = [{
        "deezer_id": a["id"], "title": a["title"], "artist": a["artist"]["name"],
        "tracks": a.get("nb_tracks"), "type": a.get("record_type"), "cover": cover(a),
    } for a in al.get("data", [])]
    return {"tracks": tracks, "albums": albums}


@app.get("/album/{deezer_id}", dependencies=[Depends(auth)])
async def album(deezer_id: int):
    """A Deezer album with its track list (for the "album you are missing" page)."""
    a = await dz(f"/album/{deezer_id}")
    tracks = [{
        "deezer_id": t["id"], "title": t["title"], "artist": t["artist"]["name"],
        "duration": t["duration"], "explicit": t.get("explicit_lyrics", False),
    } for t in a.get("tracks", {}).get("data", [])]
    return {
        "deezer_id": a["id"], "title": a["title"], "artist": a["artist"]["name"],
        "cover": cover(a), "release_date": a.get("release_date"),
        "type": a.get("record_type"), "label": a.get("label"), "duration": a.get("duration"),
        "genres": [g["name"] for g in a.get("genres", {}).get("data", [])], "tracks": tracks,
    }


@app.get("/jobs", dependencies=[Depends(auth)])
async def get_jobs():
    return sorted(jobs.JOBS.values(), key=lambda j: -j["created"])[:50]


@app.post("/jobs/{job_id}/cancel", dependencies=[Depends(auth)])
async def cancel_job(job_id: str):
    job = jobs.JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    if await jobs.cancel(job) and job.get("album_id"):
        try:
            await lidarr.stop(job["album_id"])
        except Exception as e:  # noqa: BLE001
            log.warning("lidarr stop %s: %s", job["title"], e)
            jobs.update(job, detail="Stopped here, but Lidarr did not answer and may go on by itself")
    return job


@app.post("/download", dependencies=[Depends(auth)])
async def download(req: pipeline.DownloadReq):
    return await pipeline.create(req)


# ------------------------------------------------------------------ mixes

_mix_locks: dict[str, asyncio.Lock] = {}


def _read_mixes(user: str | None) -> tuple[str, dict | None]:
    """(resolved user, stored mixes or None if not built yet). Blocking: SQLite and file reads."""
    us = mixes.users()
    user = (user or mixes.default_user()).lower()
    match = next((u for u in us if u.lower() == user), None)
    user = match or mixes.default_user()
    f = Path(mixes.out_path(user))
    if not f.exists():
        return user, None
    d = json.loads(f.read_text())
    if "kids" in d and "excluded" not in d:     # file written by an older version
        d["excluded"] = d["kids"]
    return user, d


@app.get("/mixes", dependencies=[Depends(auth)])
async def get_mixes(user: str | None = None):
    if not config.get().mixes.enabled:
        raise HTTPException(404, "mixes are disabled")
    user, d = await asyncio.to_thread(_read_mixes, user)
    if d is None:
        # one build per user at a time: the requests that waited read the file the first one wrote
        async with _mix_locks.setdefault(user, asyncio.Lock()):
            user, d = await asyncio.to_thread(_read_mixes, user)
            if d is None:
                d = await asyncio.to_thread(mixes.build, user)
    return d


@app.post("/mixes/rebuild", dependencies=[Depends(auth)])
async def rebuild_mixes():
    return await asyncio.to_thread(mixes.build_all)


# ------------------------------------------------------------------ waveforms

@app.get("/wave/{song_id}", dependencies=[Depends(auth)])
async def wave(song_id: str):
    if not config.get().waveforms.enabled:
        raise HTTPException(404, "waveforms are disabled")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", song_id):
        raise HTTPException(400)
    d = waves.cache_dir()
    f = d / f"{song_id}.json"
    if f.exists():
        return json.loads(f.read_text())
    bars = await asyncio.to_thread(waves.compute, song_id)
    if bars is None:
        raise HTTPException(404)
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(bars))
    return bars


# ------------------------------------------------------------------ lyrics

@app.post("/lyrics/fetch/{song_id}", dependencies=[Depends(auth)])
async def lyrics_fetch(song_id: str):
    s = config.get().lyrics
    if not (s.enabled and s.on_demand):
        raise HTTPException(404, "on-demand lyrics are disabled")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", song_id):
        raise HTTPException(400)
    return await lyrics.fetch_song(song_id)


@app.post("/lyrics/backfill", dependencies=[Depends(auth)])
async def lyrics_backfill(limit: int | None = None):
    if not config.get().lyrics.enabled:
        raise HTTPException(404, "lyrics are disabled")
    if not lyrics.STATUS.get("running"):
        jobs.spawn(asyncio.to_thread(lyrics.backfill, limit))
        await asyncio.sleep(0.2)
    return lyrics.status()


@app.get("/lyrics/status", dependencies=[Depends(auth)])
async def lyrics_status():
    return lyrics.status()


# ------------------------------------------------------------------ playlists

class PlaylistAdd(BaseModel):
    url: str


class FollowReq(BaseModel):
    auto_download: bool = False


async def _ref(pid: str) -> str:
    return await catalog.resolve_input(pid)


@app.get("/playlists", dependencies=[Depends(auth)])
async def playlists(country: str | None = None, group: str | None = None):
    return await catalog.entries(country, group)


@app.post("/playlists", dependencies=[Depends(auth)])
async def playlists_add(req: PlaylistAdd):
    return await catalog.add(req.url)


@app.get("/follows", dependencies=[Depends(auth)])
async def follows():
    return catalog.list_follows()


@app.post("/follows/sync", dependencies=[Depends(auth)])
async def follows_sync():
    if catalog.SYNC.get("running"):
        return dict(catalog.SYNC)
    jobs.spawn(catalog.sync_all())
    await asyncio.sleep(0.1)
    return dict(catalog.SYNC)


@app.get("/playlists/{pid}", dependencies=[Depends(auth)])
async def playlist(pid: str):
    return await catalog.with_library(await _ref(pid))


@app.delete("/playlists/{pid}", dependencies=[Depends(auth)])
async def playlist_delete(pid: str):
    if not catalog.remove(await _ref(pid)):
        raise HTTPException(404, "not a playlist added by you")
    return {"ok": True}


@app.post("/playlists/{pid}/download", dependencies=[Depends(auth)])
async def playlist_download(pid: str):
    return await catalog.start_bulk(await _ref(pid))


@app.get("/playlists/{pid}/download", dependencies=[Depends(auth)])
async def playlist_download_state(pid: str):
    return catalog.bulk_state(await _ref(pid))


@app.post("/playlists/{pid}/follow", dependencies=[Depends(auth)])
async def playlist_follow(pid: str, req: FollowReq | None = None):
    return await catalog.follow(await _ref(pid), (req or FollowReq()).auto_download)


@app.delete("/playlists/{pid}/follow", dependencies=[Depends(auth)])
async def playlist_unfollow(pid: str):
    if not catalog.unfollow(await _ref(pid)):
        raise HTTPException(404, "not followed")
    return {"ok": True}


# ------------------------------------------------------------------ deprecated /spotify aliases (older app builds)

def _sp(pid: str) -> str:
    try:
        ref = config.parse_ref(pid)
    except ValueError:
        raise HTTPException(400, "invalid playlist link") from None
    if not ref.startswith("spotify:"):
        raise HTTPException(400, "not a Spotify playlist")
    return ref


def _raw(d: dict) -> dict:
    return {**d, "id": d["id"].split(":", 1)[1]}


@app.get("/spotify", dependencies=[Depends(auth)], deprecated=True)
async def spotify_catalog(country: str | None = None):
    return [{"id": e["id"].split(":", 1)[1], "group": e["group_title"], "name": e["name"], "cover": e["cover"],
             "count": e["count"]} for e in await catalog.entries(country, provider="spotify")]


@app.post("/spotify", dependencies=[Depends(auth)], deprecated=True)
async def spotify_add(req: PlaylistAdd):
    return _raw(await catalog.add(req.url, provider="spotify"))


@app.get("/spotify/{pid}", dependencies=[Depends(auth)], deprecated=True)
async def spotify_playlist(pid: str):
    return _raw(await catalog.with_library(_sp(pid)))


@app.post("/spotify/{pid}/download", dependencies=[Depends(auth)], deprecated=True)
async def spotify_download(pid: str):
    return await catalog.start_bulk(_sp(pid))


@app.get("/spotify/{pid}/download", dependencies=[Depends(auth)], deprecated=True)
async def spotify_download_state(pid: str):
    return catalog.bulk_state(_sp(pid))
