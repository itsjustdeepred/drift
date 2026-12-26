"""Download jobs: in-memory table persisted to <data>/jobs.json.

Every job has a human `detail` (English) and a stable machine-readable `code` that apps
can translate. `state` keeps the original values: queued, searching, downloading,
upgrading (file already in the library, looking for a better one), done, failed.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid

from . import config

log = logging.getLogger("undertow.jobs")

JOBS: dict[str, dict] = {}
ACTIVE = ("queued", "searching", "downloading")
KEEP_FINISHED = 200     # finished jobs kept in memory and in jobs.json, besides those still running

# code -> default English detail. Listed in the README for app translations.
CODES = {
    "queued": "Queued",
    "done_existing": "Already in the library",
    "yt_searching": "Searching YouTube Music",
    "yt_downloading": "Downloading from YouTube Music",
    "slskd_searching": "Searching Soulseek",
    "slskd_upgrade_searching": "Ready, looking for a better file on Soulseek",
    "slskd_queued_remote": "Soulseek: queued by the remote user",
    "slskd_downloading": "Soulseek: downloading",
    "lyrics_fetching": "Fetching lyrics",
    "lidarr_lookup": "Looking up the album on MusicBrainz (Lidarr)",
    "lidarr_searching": "Lidarr is searching for the album",
    "lidarr_downloading": "Lidarr is downloading",
    "lidarr_importing": "Lidarr is importing into the library",
    "lidarr_import_blocked": "Import blocked in Lidarr: manual import needed",
    "lidarr_waiting_source": "No source yet: Lidarr keeps retrying on its own",
    "done": "Ready",
    "done_youtube_kept": "Ready: nothing better on Soulseek, the YouTube version stays",
    "done_upgrade_interrupted": "Ready (Soulseek upgrade interrupted by a restart)",
    "failed_no_source": "No download source is enabled",
    "failed_not_found": "Not found",
    "failed_lidarr_timeout": "Lidarr did not get the album in time",
    "failed_interrupted": "Interrupted by a restart",
    "failed_error": "Error",
    "cancelled": "Stopped",
}

_save_lock = threading.Lock()
_last_save = [0.0]
_tasks: set = set()
_job_tasks: dict[str, set] = {}     # job id -> its running tasks


def jobs_file():
    return config.DATA / "jobs.json"


def save_jobs():
    """Also called from yt-dlp threads: snapshot copy, then a locked atomic write."""
    snap = [dict(j) for j in list(JOBS.values())]    # prune() already limits the finished ones
    with _save_lock:
        config.DATA.mkdir(parents=True, exist_ok=True)
        tmp = config.DATA / f"jobs.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=1))
        tmp.replace(jobs_file())


def progress(job: dict | None, pct: float | None, detail: str | None = None, code: str | None = None):
    """Progress 0-100 (None = indeterminate). Written to disk at most every 2 s."""
    if job is None:
        return
    job["progress"] = None if pct is None else max(0, min(100, round(pct, 1)))
    if code is not None:
        job["code"] = code
        if detail is None:
            detail = CODES.get(code, "")
    if detail is not None:
        job["detail"] = detail
    job["updated"] = time.time()
    if time.time() - _last_save[0] > 2:
        _last_save[0] = time.time()
        try:
            save_jobs()
        except Exception:  # noqa: BLE001  (never fail a download because of the status file)
            log.exception("save_jobs")


def update(job: dict, **kw):
    if "code" in kw and "detail" not in kw:
        kw["detail"] = CODES.get(kw["code"], "")
    job.update(kw, updated=time.time())
    log.info("job %s %s: %s [%s] %s", job["id"][:8], job["title"], job["state"], job.get("code", ""), job.get("detail", ""))
    save_jobs()


def new_job(mode: str, deezer_id: int, meta: dict) -> dict:
    job = {"id": uuid.uuid4().hex, "mode": mode, "deezer_id": deezer_id,
           "title": meta["title"], "artist": meta["artist"], "cover": meta.get("cover"),
           "state": "queued", "code": "queued", "detail": "", "quality": None, "path": None,
           "lyrics": None, "created": time.time(), "updated": time.time()}
    prune()
    JOBS[job["id"]] = job
    save_jobs()
    return job


def prune():
    """Forget the oldest finished jobs beyond KEEP_FINISHED. Jobs still running are never dropped."""
    finished = [i for i, j in JOBS.items() if j["state"] not in ACTIVE + ("upgrading",)]
    for i in finished[:max(0, len(finished) - KEEP_FINISHED)]:
        del JOBS[i]


def find_active(mode: str, deezer_id: int) -> dict | None:
    return next((j for j in JOBS.values() if j["deezer_id"] == deezer_id and j["mode"] == mode
                 and j["state"] in ACTIVE + ("upgrading",)), None)


def active_tracks() -> int:
    return sum(1 for j in JOBS.values() if j["mode"] == "track" and j["state"] in ACTIVE)


def spawn(coro):
    """create_task keeping a reference (otherwise the GC may cancel the task)."""
    t = asyncio.get_event_loop().create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return t


def spawn_job(fn, job: dict, *args):
    """Run a step of a job in the background, where cancel() can reach it."""
    t = spawn(guard(fn, job, *args))
    tasks = _job_tasks.setdefault(job["id"], set())
    tasks.add(t)

    def finished(_):
        tasks.discard(t)
        if not tasks and _job_tasks.get(job["id"]) is tasks:
            del _job_tasks[job["id"]]
    t.add_done_callback(finished)
    return t


class Cancelled(Exception):
    """Raised inside a worker thread, which asyncio cannot interrupt, when its job was stopped."""


def check(job: dict | None):
    if job is not None and job.get("cancelled"):
        raise Cancelled("stopped")


async def cancel(job: dict) -> bool:
    """Stop a running job. False when it was already over."""
    if job["state"] not in ACTIVE + ("upgrading",):
        return False
    job["cancelled"] = True
    if job["state"] == "upgrading":     # the YouTube file is already in the library: it stays
        update(job, state="done", code="done_youtube_kept", progress=100)
    else:
        update(job, state="failed", code="cancelled", progress=None)
    tasks = list(_job_tasks.get(job["id"], ()))
    for t in tasks:
        t.cancel()
    if tasks:   # lets a Soulseek transfer be removed before answering
        await asyncio.wait(tasks, timeout=15)
    return True


async def guard(fn, job, *args):
    try:
        await fn(job, *args)
    except Exception as e:  # noqa: BLE001
        log.exception("job %s", job["id"])
        update(job, state="failed", code="failed_error", detail=str(e)[:300])


def load() -> list[dict]:
    """Load jobs.json after a restart. Returns album jobs whose Lidarr download should be watched again."""
    resume = []
    f = jobs_file()
    if not f.exists():
        return resume
    try:
        items = json.loads(f.read_text())
    except (OSError, ValueError):
        log.exception("jobs.json unreadable, starting empty")
        return resume
    for j in items:
        j.setdefault("code", {"done": "done", "failed": "failed_error"}.get(j.get("state"), "queued"))
        if j["state"] == "upgrading":
            # the YouTube file is already in the library: only the upgrade is lost
            j.update(state="done", code="done_upgrade_interrupted", detail=CODES["done_upgrade_interrupted"], progress=100)
        elif j["state"] == "downloading" and j.get("mode") == "album" and j.get("album_id"):
            resume.append(j)  # Lidarr carries on by itself: follow it again
        elif j["state"] in ACTIVE:
            j.update(state="failed", code="failed_interrupted", detail=CODES["failed_interrupted"])
        JOBS[j["id"]] = j
    return resume
