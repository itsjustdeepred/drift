"""Deezer playlists via the public API, and the "Deezer Charts" country chart playlists."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from .. import config

# Chart playlists of the "Deezer Charts" account (user 637006841), "Top <Country>".
# Built from https://api.deezer.com/user/637006841/playlists and verified one by one on
# 2026-11-27 by fetching /playlist/<id> and checking title and creator.
CHARTS_USER = 637006841
TOP_WORLDWIDE = 3155776842
TOP = {
    "AE": 1362491345, "AR": 1279119721, "AT": 1313615765, "AU": 1313616925, "BE": 1266968331, "BG": 1362494565,
    "BO": 1362495515, "BR": 1111141961, "CA": 1652248171, "CH": 1313617925, "CI": 1362497945, "CL": 1279119121,
    "CO": 1116188451, "CR": 1313618455, "CZ": 1266969571, "DE": 1111143121, "DK": 1313618905, "DZ": 1362501015,
    "EC": 1362501235, "EE": 1221037201, "EG": 1362501615, "ES": 1116190041, "FI": 1221034071, "FR": 1109890291,
    "GB": 1111142221, "GT": 1279118671, "HN": 1116190301, "HR": 1266971131, "HU": 1362506695, "ID": 1116188761,
    "IE": 1313619455, "IL": 1362507345, "IT": 1116187241, "JM": 1362508575, "JO": 1362508765, "JP": 1362508955,
    "KE": 1362509215, "KR": 1362510315, "LB": 1362511155, "LT": 1221037371, "LV": 1221037511, "MA": 1362512715,
    "MX": 1111142361, "MY": 1362515675, "NG": 1362516565, "NL": 1266971851, "NO": 1313619885, "PE": 1362518525,
    "PH": 1362518895, "PL": 1266972311, "PT": 1362519755, "PY": 1362520135, "RO": 1279117071, "RS": 1266972981,
    "SA": 1362521285, "SE": 1313620305, "SG": 1313620765, "SI": 1362522355, "SK": 1266973701, "SN": 1362523075,
    "SV": 1362523615, "TH": 1362524475, "TN": 1362525375, "TR": 1116189071, "UA": 1362526495, "US": 1313621735,
    "VE": 1362527605, "ZA": 1362528775,
}


class NotFound(LookupError):
    pass


async def fetch(pid: str) -> dict:
    s = config.get()
    cap = s.playlists.max_tracks
    async with httpx.AsyncClient(timeout=s.metadata.timeout) as c:
        r = await c.get(f"https://api.deezer.com/playlist/{pid}")
        d = r.json()
        if r.status_code != 200 or "error" in d:
            raise NotFound(f"Deezer playlist {pid} not found")
        tracks, index = [], 0
        while len(tracks) < cap:
            page = (await c.get(f"https://api.deezer.com/playlist/{pid}/tracks",
                                params={"index": index, "limit": min(100, cap - len(tracks))})).json()
            if "error" in page:     # e.g. the request quota: a shortened list would replace the user's copy
                raise HTTPException(502, f"Deezer playlist {pid}: incomplete answer, try again later")
            data = page.get("data") or []
            for t in data:
                if not t.get("readable", True) and not t.get("title"):
                    continue
                tracks.append({"title": t["title"], "artists": [t["artist"]["name"]], "duration": t.get("duration") or 0,
                               "deezer_id": t["id"]})
            if not data or not page.get("next"):
                break
            index += len(data)
    return {"name": d.get("title"), "cover": d.get("picture_xl") or d.get("picture_big"), "tracks": tracks[:cap]}
