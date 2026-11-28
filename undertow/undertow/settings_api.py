"""Settings page and API: GET /settings (HTML), GET/PUT /api/settings, connection tests, status."""
from __future__ import annotations

import asyncio
import hmac
import logging
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Body, Depends, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError

from . import NAME, VERSION, config, jobs, library, lyrics, state

log = logging.getLogger("undertow.settings")
router = APIRouter()
PAGE = Path(__file__).with_name("settings_page.html")


def auth(authorization: str = Header(default="")):
    if not config.TOKEN:
        raise HTTPException(503, "UNDERTOW_TOKEN is not set: the API is disabled")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {config.TOKEN}".encode()):
        raise HTTPException(401, "token")


@router.get("/settings", response_class=HTMLResponse, include_in_schema=False)
async def settings_page():
    return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


def _schema() -> dict:
    return config.Settings.model_json_schema()


@router.get("/api/settings", dependencies=[Depends(auth)])
async def get_settings():
    return {"settings": config.masked_dump(config.get()), "schema": _schema(),
            "env": {"token": "set via UNDERTOW_TOKEN" if config.TOKEN else "NOT SET", "data_dir": str(config.DATA),
                    "port": config.PORT}}


def _errors(e: ValidationError) -> list[dict]:
    return [{"loc": ".".join(str(x) for x in err["loc"]), "msg": err["msg"]} for err in e.errors()]


def _draft(body: dict | None) -> config.Settings:
    if not body:
        return config.get()
    data = body.get("settings", body)
    return config.Settings.model_validate(config.unmask(data, config.get()))


@router.put("/api/settings", dependencies=[Depends(auth)])
async def put_settings(body: dict = Body(...)):
    try:
        s = _draft(body)
    except ValidationError as e:
        return JSONResponse({"ok": False, "errors": _errors(e)}, status_code=422)
    config.save(s)
    return {"ok": True, "settings": config.masked_dump(s)}


# ------------------------------------------------------------------ connection tests

async def _t_navidrome_db() -> tuple[bool, str]:
    def run():
        c = library.connect()
        try:
            n = c.execute("select count(*) from media_file").fetchone()[0]
            us = [r[0] for r in c.execute("select user_name from user")]
        finally:
            c.close()
        sample = library.iter_tracks()
        first = next(sample, None)
        where = ""
        if first:
            where = f"; first file {'found' if first[0].is_file() else 'NOT found'} at {first[0]}"
        return True, f"{n} tracks, users: {', '.join(us)}{where}"
    return await asyncio.to_thread(run)


async def _t_deezer() -> tuple[bool, str]:
    async with httpx.AsyncClient(timeout=config.get().metadata.timeout) as c:
        r = await c.get("https://api.deezer.com/chart/0/tracks", params={"limit": 1})
    t = (r.json().get("data") or [{}])[0]
    return r.status_code == 200, f"Deezer OK (chart #1: {t.get('artist', {}).get('name', '?')} - {t.get('title', '?')})"


async def _t_spotify() -> tuple[bool, str]:
    from .playlists import spotify
    d = await spotify.fetch(spotify.TOP50_GLOBAL)
    return bool(d["tracks"]), f"Spotify embed OK ({d['name']}: {len(d['tracks'])} tracks)"


async def _t_lrclib() -> tuple[bool, str]:
    return await asyncio.to_thread(lyrics.test)


async def _t_slskd():
    from .downloads import slskd
    return await slskd.test()


async def _t_lidarr():
    from .downloads import lidarr
    return await lidarr.test()


async def _t_audiomuse():
    from . import mixes
    return await asyncio.to_thread(mixes.test_audiomuse)


async def _t_lastfm():
    from .playlists import lastfm
    return await lastfm.test()


async def _t_youtube():
    from .downloads import youtube
    v = await asyncio.to_thread(youtube.version)
    return (v is not None), (f"yt-dlp {v}" if v else "yt-dlp is not installed")


TESTS = {"navidrome_db": _t_navidrome_db, "deezer": _t_deezer, "spotify": _t_spotify, "lrclib": _t_lrclib,
         "slskd": _t_slskd, "lidarr": _t_lidarr, "audiomuse": _t_audiomuse, "lastfm": _t_lastfm, "youtube": _t_youtube}


@router.post("/api/settings/test/{service}", dependencies=[Depends(auth)])
async def test_service(service: str, body: dict | None = Body(default=None)):
    """Test a connection with the saved settings, or with the unsaved draft sent in the body."""
    fn = TESTS.get(service)
    if fn is None:
        raise HTTPException(404, f"unknown service; one of: {', '.join(TESTS)}")
    try:
        draft = _draft(body)
    except ValidationError as e:
        return {"ok": False, "message": "settings are invalid: " + "; ".join(f"{x['loc']}: {x['msg']}" for x in _errors(e))}
    token = config.override(draft)
    try:
        ok, msg = await asyncio.wait_for(fn(), timeout=45)
    except asyncio.TimeoutError:
        ok, msg = False, "timed out"
    except Exception as e:  # noqa: BLE001
        ok, msg = False, f"{type(e).__name__}: {getattr(e, 'detail', None) or e}"[:300]
    finally:
        config.override_reset(token)
    return {"ok": bool(ok), "message": msg}


# ------------------------------------------------------------------ helpers for the settings page

@router.get("/api/settings/users", dependencies=[Depends(auth)])
async def navidrome_users():
    """Navidrome users, for the user pickers. `{ok, users: [{name, admin}]}`; ok=false if the database is unreachable."""
    try:
        return {"ok": True, "users": await asyncio.to_thread(library.users)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "users": [], "message": f"{type(e).__name__}: {e}"[:200]}


@router.get("/api/settings/playlist", dependencies=[Depends(auth)])
async def playlist_info(ref: str):
    """Resolve a pasted link or reference and return `{id, name, cover, count}` (cached, no library matching).
    400 if the link is not a playlist; `{id, error}` if it cannot be read right now."""
    from .playlists import catalog
    pid = await catalog.resolve_input(ref)
    try:
        d = await asyncio.wait_for(catalog.fetch(pid), timeout=20)
    except asyncio.TimeoutError:
        return {"id": pid, "error": "timed out"}
    except HTTPException as e:
        return {"id": pid, "error": str(e.detail)}
    except Exception as e:  # noqa: BLE001
        return {"id": pid, "error": f"{type(e).__name__}: {e}"[:200]}
    return {"id": pid, "name": d.get("name"), "cover": d.get("cover"), "count": len(d.get("tracks") or [])}


# ------------------------------------------------------------------ status

@router.get("/api/status", dependencies=[Depends(auth)])
async def status():
    from .downloads import lidarr, slskd, youtube
    from .playlists import catalog, lastfm
    s = config.get()
    st = state.load()
    return {
        "name": NAME, "version": VERSION, "yt_dlp": youtube.version(),
        "features": {
            "deezer_metadata": s.metadata.deezer_enabled, "youtube": s.downloads.youtube.enabled,
            "slskd": slskd.usable(), "lidarr": lidarr.usable(), "lyrics": s.lyrics.enabled,
            "lyrics_on_demand": s.lyrics.enabled and s.lyrics.on_demand, "lyrics_backfill": s.lyrics.backfill_enabled,
            "waveforms": s.waveforms.enabled, "mixes": s.mixes.enabled, "audiomuse": bool(s.mixes.audiomuse_url),
            "exclusions": s.mixes.exclusions.enabled, "spotify": s.playlists.providers.spotify,
            "deezer_playlists": s.playlists.providers.deezer, "lastfm": lastfm.usable(),
            "follow_sync": s.playlists.follow_sync_enabled,
        },
        "mixes_last_build": st.get("mixes_last_build"),
        "lyrics_last_backfill": st.get("lyrics_last_backfill"),
        "lyrics_backfill_running": lyrics.STATUS.get("running", False),
        "follows_last_sync": st.get("follows_last_sync"),
        "follows": len(catalog.load_follows()),
        "active_jobs": sum(1 for j in jobs.JOBS.values() if j["state"] in jobs.ACTIVE + ("upgrading",)),
        "time": int(time.time()),
    }
