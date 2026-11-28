"""Soulseek via slskd: search, pick the best file, download it, return its local path."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from glob import escape as glob_escape
from pathlib import Path

import httpx

from .. import config
from ..jobs import progress
from ..util import LOSSLESS, is_variant, tokens_match

log = logging.getLogger("undertow.slskd")


def usable() -> bool:
    s = config.get().downloads.slskd
    return s.enabled and bool(s.url) and bool(s.api_key)


async def fetch(meta: dict, job: dict | None = None) -> Path | None:
    s = config.get().downloads.slskd
    if not usable():
        return None
    async with httpx.AsyncClient(base_url=f"{s.url.rstrip('/')}/api/v0", headers={"X-API-Key": s.api_key}, timeout=30) as c:
        sid = str(uuid.uuid4())
        r = await c.post("/searches", json={"id": sid, "searchText": f"{meta['artist']} {meta['title']}",
                                            "searchTimeout": s.search_timeout * 1000, "fileLimit": 2000})
        r.raise_for_status()
        try:
            return await _search_and_get(c, sid, meta, job)
        finally:
            try:
                await c.delete(f"/searches/{sid}")
            except httpx.HTTPError:
                pass


async def _search_and_get(c: httpx.AsyncClient, sid: str, meta: dict, job: dict | None) -> Path | None:
    s = config.get().downloads.slskd
    deadline = time.time() + s.search_timeout + 60
    while time.time() < deadline:
        await asyncio.sleep(2)
        st = (await c.get(f"/searches/{sid}")).json()
        if st.get("isComplete"):
            break
    resp = (await c.get(f"/searches/{sid}/responses")).json()
    if not isinstance(resp, list):
        return None

    rank = {f: i for i, f in enumerate(s.formats)}
    best = None
    for u in resp:
        for f in u.get("files", []):
            name = f["filename"].replace("\\", "/").rsplit("/", 1)[-1]
            ext = name.rsplit(".", 1)[-1].lower()
            if ext not in rank:
                continue
            if ext not in LOSSLESS and (f.get("bitRate") or 0) < s.min_bitrate:
                continue
            # without a duration a different version cannot be ruled out: skip
            if not f.get("length") or abs(f["length"] - meta["duration"]) > s.duration_tolerance:
                continue
            if not tokens_match(meta["title"], name) or not tokens_match(meta["artist"], f["filename"], 0.5):
                continue
            if is_variant(meta["title"], name):
                continue
            score = (-rank[ext], u.get("hasFreeUploadSlot", False), -u.get("queueLength", 0), u.get("uploadSpeed", 0))
            if best is None or score > best[0]:
                best = (score, u["username"], f)
    if not best:
        log.info("slskd: nothing for %s - %s (%d responses)", meta["artist"], meta["title"], len(resp))
        return None

    _, user, f = best
    downloads = Path(s.downloads_dir)
    r = await c.post(f"/transfers/downloads/{user}", json=[{"filename": f["filename"], "size": f["size"]}])
    r.raise_for_status()
    deadline = time.time() + s.transfer_timeout * 60
    xfer_id = None
    ext = f["filename"].rsplit(".", 1)[-1].upper()
    while time.time() < deadline:
        await asyncio.sleep(5)
        d = (await c.get(f"/transfers/downloads/{user}")).json()
        for dr in d.get("directories", []):
            for x in dr.get("files", []):
                if x["filename"] != f["filename"]:
                    continue
                xfer_id = x.get("id") or xfer_id
                st = x.get("state", "")
                pct = x.get("percentComplete")
                if pct is None and x.get("size"):
                    pct = (x.get("bytesTransferred") or 0) * 100 / x["size"]
                if "InProgress" in st:
                    progress(job, pct, f"Soulseek: downloading the {ext}", code="slskd_downloading")
                elif "Queued" in st:
                    progress(job, None, f"Soulseek: queued by the remote user for the {ext}", code="slskd_queued_remote")
                if "Succeeded" in st:
                    parts = f["filename"].replace("\\", "/").split("/")
                    local = downloads / parts[-2] / parts[-1]
                    if local.exists():
                        return local
                    # folder renamed by slskd: accept only a file with the same name AND the same size
                    hits = [h for h in await asyncio.to_thread(lambda: list(downloads.rglob(glob_escape(parts[-1]))))
                            if h.stat().st_size == f["size"]]
                    return hits[0] if hits else None
                if any(k in st for k in ("Errored", "Rejected", "Cancelled", "TimedOut", "Failed")):
                    log.info("slskd %s: %s", user, st)
                    return None
    log.info("slskd: timeout for %s", f["filename"])
    if xfer_id:  # no leftovers in the downloads folder that finish later
        try:
            await c.delete(f"/transfers/downloads/{user}/{xfer_id}", params={"remove": "true"})
        except httpx.HTTPError:
            pass
    return None


async def test() -> tuple[bool, str]:
    s = config.get().downloads.slskd
    if not s.url:
        return False, "URL not set"
    async with httpx.AsyncClient(timeout=10, headers={"X-API-Key": s.api_key}) as c:
        r = await c.get(f"{s.url.rstrip('/')}/api/v0/application")
    if r.status_code == 401:
        return False, "API key rejected (401)"
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    d = r.json()
    server = (d.get("server") or {}).get("state") or "unknown"
    ver = (d.get("version") or {}).get("full") or (d.get("version") or {}).get("current") or ""
    return True, f"slskd {ver} reachable, Soulseek server: {server}".replace("  ", " ")
