"""Spotify editorial playlists, read from the public embed page: no login and no Web API
(which since 2024 no longer serves Spotify-owned playlists to new apps). Max 100 tracks."""
from __future__ import annotations

import json
import re

import httpx

# Top 50 per country (ISO code); verified on the embed page on 2026-11-27
TOP50 = {
    "IT": "37i9dQZEVXbIQnj7RRhdSX", "US": "37i9dQZEVXbLRQDuF5jeBp", "NL": "37i9dQZEVXbKCF6dqVpDkS",
    "DE": "37i9dQZEVXbJiZcmkrIHGU", "FR": "37i9dQZEVXbIPWwFssbupI", "ES": "37i9dQZEVXbNFJfN1Vw8d9",
    "GB": "37i9dQZEVXbLnolsZ8PSNw", "BR": "37i9dQZEVXbMXbN3EUUhlg", "MX": "37i9dQZEVXbO3qyFxbkOE1",
    "CA": "37i9dQZEVXbKj23U1GF4IR", "AU": "37i9dQZEVXbJPcfkRz0wJ0", "SE": "37i9dQZEVXbLoATJ81JYXz",
    "PT": "37i9dQZEVXbKyJS56d1pgi", "BE": "37i9dQZEVXbJNSeeHswcKB", "CH": "37i9dQZEVXbJiyhoAPEfMK",
    "AT": "37i9dQZEVXbKNHh6NIXu36", "PL": "37i9dQZEVXbN6itCcaL3Tt", "JP": "37i9dQZEVXbKXQ4mDTEBXq",
    "AR": "37i9dQZEVXbMMy2roB9myp",
}
TOP50_GLOBAL = "37i9dQZEVXbMDoHDwVN2tF"
TODAYS_TOP_HITS = "37i9dQZF1DXcBWIGoYBM5M"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"


class NotFound(LookupError):
    pass


async def fetch(pid: str) -> dict:
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": UA}) as c:
        r = await c.get(f"https://open.spotify.com/embed/playlist/{pid}")
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', r.text, re.S)
    if r.status_code != 200 or not m:
        raise NotFound(f"Spotify playlist {pid} not found")
    e = json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    src = (e.get("coverArt") or {}).get("sources") or []
    return {"name": e.get("name") or e.get("title"), "cover": src[0]["url"] if src else None,
            "tracks": [{"title": t["title"],
                        "artists": [a.strip() for a in t.get("subtitle", "").replace("\xa0", " ").split(",") if a.strip()],
                        "duration": round((t.get("duration") or 0) / 1000)} for t in e.get("trackList", [])]}
