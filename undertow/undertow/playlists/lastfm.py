"""Last.fm: country charts (geo.getTopTracks) and a similar-tracks client kept ready for later.
Scrobbling is not done here: Navidrome forwards scrobbles to Last.fm / ListenBrainz itself."""
from __future__ import annotations

import httpx

from .. import config

API = "https://ws.audioscrobbler.com/2.0/"

# ISO 3166-1 alpha-2 -> country name as Last.fm expects it
COUNTRIES = {
    "AE": "United Arab Emirates", "AR": "Argentina", "AT": "Austria", "AU": "Australia", "BE": "Belgium",
    "BG": "Bulgaria", "BO": "Bolivia", "BR": "Brazil", "CA": "Canada", "CH": "Switzerland", "CL": "Chile",
    "CO": "Colombia", "CR": "Costa Rica", "CZ": "Czech Republic", "DE": "Germany", "DK": "Denmark", "EC": "Ecuador",
    "EE": "Estonia", "EG": "Egypt", "ES": "Spain", "FI": "Finland", "FR": "France", "GB": "United Kingdom",
    "GR": "Greece", "GT": "Guatemala", "HN": "Honduras", "HR": "Croatia", "HU": "Hungary", "ID": "Indonesia",
    "IE": "Ireland", "IL": "Israel", "IN": "India", "IS": "Iceland", "IT": "Italy", "JP": "Japan",
    "KR": "Korea, Republic of", "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia", "MA": "Morocco",
    "MX": "Mexico", "MY": "Malaysia", "NG": "Nigeria", "NL": "Netherlands", "NO": "Norway", "NZ": "New Zealand",
    "PE": "Peru", "PH": "Philippines", "PL": "Poland", "PT": "Portugal", "PY": "Paraguay", "RO": "Romania",
    "RS": "Serbia", "SA": "Saudi Arabia", "SE": "Sweden", "SG": "Singapore", "SI": "Slovenia", "SK": "Slovakia",
    "TH": "Thailand", "TR": "Turkey", "TW": "Taiwan", "UA": "Ukraine", "US": "United States", "UY": "Uruguay",
    "VE": "Venezuela", "VN": "Viet Nam", "ZA": "South Africa",
}


class NotFound(LookupError):
    pass


def usable() -> bool:
    s = config.get()
    return s.playlists.providers.lastfm and bool(s.lastfm.api_key)


async def _call(method: str, **params) -> dict:
    s = config.get()
    async with httpx.AsyncClient(timeout=s.metadata.timeout) as c:
        r = await c.get(API, params={"method": method, "api_key": s.lastfm.api_key, "format": "json", **params})
    d = r.json()
    if "error" in d:
        raise NotFound(f"Last.fm {method}: {d.get('message')}")
    return d


async def fetch_geo(iso: str) -> dict:
    name = COUNTRIES.get(iso.upper())
    if not name:
        raise NotFound(f"no Last.fm chart for {iso}")
    d = await _call("geo.gettoptracks", country=name, limit=min(200, config.get().playlists.max_tracks))
    tracks = [{"title": t["name"], "artists": [t["artist"]["name"]], "duration": int(t.get("duration") or 0)}
              for t in (d.get("tracks") or {}).get("track", [])]
    return {"name": f"Last.fm Top Tracks: {name}", "cover": None, "tracks": tracks}


async def similar(artist: str, track: str, limit: int = 50) -> list[dict]:
    """track.getSimilar, not used yet."""
    d = await _call("track.getsimilar", artist=artist, track=track, limit=limit, autocorrect=1)
    return [{"title": t["name"], "artists": [t["artist"]["name"]], "duration": int(t.get("duration") or 0),
             "match": float(t.get("match") or 0)} for t in (d.get("similartracks") or {}).get("track", [])]


async def test() -> tuple[bool, str]:
    if not config.get().lastfm.api_key:
        return False, "API key not set"
    d = await _call("geo.gettoptracks", country="United States", limit=1)
    t = ((d.get("tracks") or {}).get("track") or [{}])[0]
    return True, f"Last.fm OK (US #1: {t.get('artist', {}).get('name', '?')} - {t.get('name', '?')})"
