"""Public Deezer API: search, track/album metadata, and finding a Deezer track for a title."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

import httpx
from fastapi import HTTPException

from . import config
from .util import norm, tokens_match

DZ = "https://api.deezer.com"


def check_enabled():
    if not config.get().metadata.deezer_enabled:
        raise HTTPException(503, "Deezer metadata is disabled in settings")


async def dz(path: str, **params) -> dict:
    check_enabled()
    async with httpx.AsyncClient(timeout=config.get().metadata.timeout) as c:
        r = await c.get(f"{DZ}{path}", params=params)
        r.raise_for_status()
        d = r.json()
        if isinstance(d, dict) and "error" in d:
            raise HTTPException(502, f"deezer: {d['error']}")
        return d


def dz_sync(path: str, **params) -> dict:
    """Blocking variant, for code running in worker threads (mixes)."""
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{DZ}{path}{'?' + q if q else ''}", timeout=config.get().metadata.timeout) as r:
        return json.load(r)


def cover(o: dict) -> str | None:
    return o.get("cover_xl") or o.get("cover_big") or o.get("picture_xl") or o.get("picture_big")


async def find_track(t: dict) -> int | None:
    """Deezer track id for {title, artists, duration} (playlists from providers without Deezer ids)."""
    artist = t["artists"][0] if t["artists"] else ""
    title = re.sub(r"\((feat|ft|with)\.?[^)]*\)", "", t["title"], flags=re.I).strip()
    for q in (f'artist:"{artist}" track:"{title}"', f"{artist} {title}"):
        try:
            res = (await dz("/search", q=q, limit=5)).get("data", [])
        except Exception:  # noqa: BLE001
            continue
        for r in res:
            if norm(r["artist"]["name"]) == norm(artist) or tokens_match(artist, r["artist"]["name"]):
                if not t.get("duration") or abs(r["duration"] - t["duration"]) <= 10:
                    return r["id"]
    return None
