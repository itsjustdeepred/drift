import asyncio
from pathlib import Path

import httpx
import pytest

from undertow import jobs, util
from undertow.downloads import pipeline, slskd, youtube
from undertow.util import existing_audio, withext

META = {"title": "Song", "artist": "Artist", "album": "Album", "duration": 200, "cover": None}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    jobs.JOBS.clear()
    monkeypatch.setattr(jobs, "save_jobs", lambda: None)
    yield
    jobs.JOBS.clear()


# ------------------------------------------------------------------ slskd file names

def test_local_path():
    d = Path("/downloads")
    assert slskd.local_path(d, "@@share\\Music\\Album\\01 Song.flac") == d / "Album" / "01 Song.flac"
    assert slskd.local_path(d, "Album/01 Song.flac") == d / "Album" / "01 Song.flac"
    assert slskd.local_path(d, "01 Song.flac") is None
    assert slskd.local_path(d, "\\01 Song.flac") is None
    assert slskd.local_path(d, "..\\01 Song.flac") is None


def test_slskd_limiter(monkeypatch):
    monkeypatch.setattr(slskd, "usable", lambda: True)
    running = peak = 0

    async def fake(meta, job):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        if meta.get("boom"):
            raise RuntimeError("boom")
        return None

    monkeypatch.setattr(slskd, "_fetch", fake)
    monkeypatch.setattr(slskd, "_slot_free", None)
    monkeypatch.setattr(slskd, "_running", 0)

    async def main():
        res = await asyncio.gather(*(slskd.fetch({"boom": i == 0}) for i in range(8)), return_exceptions=True)
        assert sum(isinstance(r, RuntimeError) for r in res) == 1

    asyncio.run(main())
    limit = slskd.config.get().downloads.slskd.max_concurrent
    assert 1 <= peak <= limit and slskd._running == 0


def test_slskd_transfer_survives_a_missed_answer(monkeypatch, tmp_path):
    (tmp_path / "Album").mkdir()
    (tmp_path / "Album" / "Artist - Song.flac").write_bytes(b"x")
    remote = "Music\\Album\\Artist - Song.flac"
    answers = [httpx.ReadTimeout("slow"), httpx.Response(502, text="bad gateway"),
               httpx.Response(200, json={"directories": [{"files": [
                   {"id": "1", "filename": remote, "state": "Completed, Succeeded"}]}]})]

    def handler(req):
        path = req.url.path
        if path.endswith("/responses"):
            return httpx.Response(200, json=[{"username": "u", "files": [
                {"filename": remote, "size": 1, "length": 200}]}])
        if path.startswith("/searches"):
            return httpx.Response(200, json={"isComplete": True})
        if req.method == "POST":
            return httpx.Response(201)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    async def no_wait(_):
        pass

    s = slskd.config.get().model_copy(deep=True)
    s.downloads.slskd.downloads_dir = str(tmp_path)
    monkeypatch.setattr(slskd.asyncio, "sleep", no_wait)

    async def main():
        token = slskd.config.override(s)
        try:
            async with httpx.AsyncClient(base_url="http://slskd", transport=httpx.MockTransport(handler)) as c:
                return await slskd._search_and_get(c, "sid", META, None)
        finally:
            slskd.config.override_reset(token)

    assert asyncio.run(main()) == tmp_path / "Album" / "Artist - Song.flac"
    assert not answers


# ------------------------------------------------------------------ jobs

def test_prune_keeps_active_jobs(monkeypatch):
    monkeypatch.setattr(jobs, "KEEP_FINISHED", 3)
    first = jobs.new_job("track", 1, META)                 # stays queued
    up = jobs.new_job("track", 2, META)
    up["state"] = "upgrading"
    for n in range(10, 20):
        jobs.new_job("track", n, META)["state"] = "done"
    jobs.new_job("track", 99, META)
    assert first["id"] in jobs.JOBS and up["id"] in jobs.JOBS
    done = [j["deezer_id"] for j in jobs.JOBS.values() if j["state"] == "done"]
    assert done == [17, 18, 19]


# ------------------------------------------------------------------ pipeline

def test_old_active_job_survives_a_restart(monkeypatch, tmp_path):
    monkeypatch.undo()                  # the real save_jobs
    monkeypatch.setattr(jobs.config, "DATA", tmp_path)
    album = {"id": "album", "mode": "album", "deezer_id": 1, "title": "t", "state": "downloading", "album_id": 7}
    jobs.JOBS["album"] = album
    for i in range(jobs.KEEP_FINISHED + 5):
        jobs.JOBS[str(i)] = {"id": str(i), "mode": "track", "deezer_id": i, "title": "t", "state": "done"}
    jobs.save_jobs()
    jobs.JOBS.clear()
    assert [j["id"] for j in jobs.load()] == ["album"]


def test_create_deduplicates_concurrent_requests(monkeypatch):
    calls = []

    async def fake_dz(path, **kw):
        calls.append(path)
        await asyncio.sleep(0.01)
        return {"title": "Song", "artist": {"name": "Artist"}, "album": {"title": "Album"}, "duration": 200}

    async def runner(job, meta):
        await asyncio.sleep(0.05)

    monkeypatch.setattr(pipeline, "dz", fake_dz)
    monkeypatch.setattr(pipeline, "run_track", runner)

    async def main():
        req = pipeline.DownloadReq(mode="track", deezer_id=7)
        a, b, c = await asyncio.gather(pipeline.create(req), pipeline.create(req),
                                       pipeline.create(pipeline.DownloadReq(mode="track", deezer_id=8)))
        assert a["id"] == b["id"] != c["id"]
        await asyncio.sleep(0.1)

    asyncio.run(main())
    assert len(jobs.JOBS) == 2 and len(calls) == 2 and not pipeline._creating


def _setup_track(monkeypatch, tmp_path, sources, upgrade=False):
    async def no_cover(url):
        return None

    async def no_lyrics(job, path, meta):
        return None

    monkeypatch.setattr(pipeline, "singles_stem", lambda meta: tmp_path / "Artist - Song")
    monkeypatch.setattr(pipeline, "track_sources", lambda: sources)
    monkeypatch.setattr(pipeline, "fetch_cover", no_cover)
    monkeypatch.setattr(pipeline.lyrics, "for_track", no_lyrics)
    monkeypatch.setattr(pipeline.youtube, "pick", lambda meta: "vid")
    s = pipeline.config.get().model_copy(deep=True)
    s.downloads.slskd.upgrade_after_youtube = upgrade
    monkeypatch.setattr(pipeline.config, "get", lambda: s)


def _yt_fail(vid, stem, job):
    raise RuntimeError("Sign in to confirm you are not a bot")


def test_youtube_error_falls_through_to_soulseek(monkeypatch, tmp_path):
    _setup_track(monkeypatch, tmp_path, ["youtube", "slskd"])
    src = tmp_path / "incoming.flac"
    src.write_bytes(b"x")

    async def fetch(meta, job):
        return src

    monkeypatch.setattr(pipeline.youtube, "download", _yt_fail)
    monkeypatch.setattr(pipeline.slskd, "fetch", fetch)
    monkeypatch.setattr(pipeline, "tag", lambda *a: None)
    job = jobs.new_job("track", 1, META)
    asyncio.run(jobs.guard(pipeline.run_track, job, META))
    assert job["state"] == "done" and job["path"].endswith("Artist - Song.flac")


def test_youtube_error_without_soulseek_reports_the_reason(monkeypatch, tmp_path):
    _setup_track(monkeypatch, tmp_path, ["youtube"])
    monkeypatch.setattr(pipeline.youtube, "download", _yt_fail)
    job = jobs.new_job("track", 1, META)
    asyncio.run(jobs.guard(pipeline.run_track, job, META))
    assert job["state"] == "failed" and job["code"] == "failed_error" and "bot" in job["detail"]


def test_tag_error_does_not_fail_the_job(monkeypatch, tmp_path):
    _setup_track(monkeypatch, tmp_path, ["youtube"])

    def download(vid, stem, job):
        p = stem.parent / (stem.name + ".opus")
        p.write_bytes(b"x")
        return p

    def bad_tag(*a):
        raise ValueError("broken header")

    monkeypatch.setattr(pipeline.youtube, "download", download)
    monkeypatch.setattr(pipeline, "tag", bad_tag)
    job = jobs.new_job("track", 1, META)
    asyncio.run(jobs.guard(pipeline.run_track, job, META))
    assert job["state"] == "done" and job["code"] == "done"


def test_cancellation_is_not_swallowed(monkeypatch, tmp_path):
    _setup_track(monkeypatch, tmp_path, ["youtube", "slskd"])

    def cancelled(vid, stem, job):
        raise asyncio.CancelledError

    monkeypatch.setattr(pipeline.youtube, "download", cancelled)
    job = jobs.new_job("track", 1, META)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(pipeline.run_track(job, META))


# ------------------------------------------------------------------ yt-dlp update

def test_self_update_reloads_yt_dlp(monkeypatch, tmp_path):
    import subprocess
    import sys
    import types

    from undertow import config
    from undertow.downloads import youtube

    old = types.ModuleType("yt_dlp")
    old.__path__ = []
    old_version = types.ModuleType("yt_dlp.version")
    old_version.__version__ = "1"
    old.version = old_version
    monkeypatch.setitem(sys.modules, "yt_dlp", old)
    monkeypatch.setitem(sys.modules, "yt_dlp.version", old_version)
    monkeypatch.setattr(config, "DATA", tmp_path)

    def pip(*_a, **kw):
        base = kw["env"]["PYTHONUSERBASE"]
        d = Path(youtube.sysconfig.get_path("purelib", f"{youtube.os.name}_user", vars={"userbase": base})) / "yt_dlp"
        d.mkdir(parents=True)
        (d / "__init__.py").write_text("")
        (d / "version.py").write_text("__version__ = '2'")
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(youtube.subprocess, "run", pip)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert youtube.version() == "1"
    assert youtube.self_update() == "2"


# ------------------------------------------------------------------ files entering the library

def _fake_ydl(monkeypatch, action):
    import yt_dlp

    class FakeYDL:
        def __init__(self, opts):
            self.tmpl = opts["outtmpl"]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def download(self, urls):
            action(Path(self.tmpl.replace("%(ext)s", "webm")))

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)


def test_failed_youtube_download_leaves_nothing_in_the_library(monkeypatch, tmp_path):
    def broken(p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"half")
        raise RuntimeError("conversion failed")

    monkeypatch.setattr(youtube.config, "DATA", tmp_path / "data")
    _fake_ydl(monkeypatch, broken)
    stem = tmp_path / "music" / "Artist" / "Artist - Song"
    with pytest.raises(RuntimeError, match="conversion failed"):
        youtube.download("vid", stem)
    assert existing_audio(stem) is None
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_youtube_download_lands_under_its_exact_name(monkeypatch, tmp_path):
    monkeypatch.setattr(youtube.config, "DATA", tmp_path / "data")
    _fake_ydl(monkeypatch, lambda p: p.write_bytes(b"audio"))
    stem = tmp_path / "music" / "A" / "A - 50% off %(title)s $HOME"
    assert youtube.download("vid", stem) == stem.with_name(stem.name + ".webm")
    assert existing_audio(stem).read_bytes() == b"audio"


def test_interrupted_copy_is_not_taken_for_a_track(monkeypatch, tmp_path):
    src = tmp_path / "slskd" / "x.flac"
    src.parent.mkdir()
    src.write_bytes(b"complete")
    stem = tmp_path / "music" / "Artist - Song"

    def other_volume(*a):
        raise OSError(18, "Invalid cross-device link")

    def disk_full(s, d, **kw):
        Path(d).write_bytes(b"comp")
        assert existing_audio(stem) is None         # what a request sees while the copy runs
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(util.os, "rename", other_volume)
    monkeypatch.setattr(util.shutil, "copy2", disk_full)
    with pytest.raises(OSError, match="No space"):
        util.place(src, withext(stem, ".flac"))
    assert src.exists() and not list(stem.parent.iterdir())


# ------------------------------------------------------------------ stopping a job

def test_cancel_removes_the_soulseek_transfer(monkeypatch):
    remote = "Music\\Album\\Artist - Song.flac"
    deleted = []

    def handler(req):
        path = req.url.path
        if req.method == "DELETE":
            deleted.append(path)
            return httpx.Response(204)
        if path.endswith("/responses"):
            return httpx.Response(200, json=[{"username": "u", "files": [{"filename": remote, "size": 1, "length": 200}]}])
        if path.startswith("/searches"):
            return httpx.Response(200, json={"isComplete": True})
        if req.method == "POST":
            return httpx.Response(201)
        return httpx.Response(200, json={"directories": [{"files": [
            {"id": "7", "filename": remote, "state": "Queued, Remotely"},
            {"id": "8", "filename": "other.flac", "state": "InProgress"}]}]})

    real_sleep = asyncio.sleep
    monkeypatch.setattr(slskd.asyncio, "sleep", lambda _: real_sleep(0.001))

    async def fetch(job):
        async with httpx.AsyncClient(base_url="http://slskd", transport=httpx.MockTransport(handler)) as c:
            await slskd._search_and_get(c, "sid", META, job)

    async def main():
        job = jobs.new_job("track", 1, META)
        jobs.spawn_job(fetch, job)
        while job["code"] != "slskd_queued_remote":
            await real_sleep(0.001)
        assert await jobs.cancel(job)
        assert not await jobs.cancel(job)       # already over
        await real_sleep(0)
        return job

    job = asyncio.run(main())
    assert (job["state"], job["code"]) == ("failed", "cancelled")
    assert deleted == ["/transfers/downloads/u/7"]
    assert jobs.find_active("track", 1) is None and job["id"] not in jobs._job_tasks


def test_cancel_an_upgrade_keeps_the_youtube_file():
    job = jobs.new_job("track", 1, META)
    job["state"] = "upgrading"
    assert asyncio.run(jobs.cancel(job))
    assert (job["state"], job["code"]) == ("done", "done_youtube_kept")


def test_cancelled_youtube_download_leaves_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(youtube.config, "DATA", tmp_path / "data")
    job = jobs.new_job("track", 1, META)

    def stopped_meanwhile(p):
        p.write_bytes(b"audio")
        job["cancelled"] = True

    _fake_ydl(monkeypatch, stopped_meanwhile)
    with pytest.raises(jobs.Cancelled):
        youtube.download("vid", tmp_path / "music" / "Artist - Song", job)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_lidarr_stop(monkeypatch):
    from undertow.downloads import lidarr
    calls = []

    def handler(req):
        calls.append((req.method, req.url.path))
        if req.method == "GET":
            return httpx.Response(200, json=[{"id": 1}, {"id": 2}])
        return httpx.Response(404 if req.url.path == "/queue/2" else 200, json={})

    monkeypatch.setattr(lidarr, "_client", lambda: httpx.AsyncClient(base_url="http://lidarr", transport=httpx.MockTransport(handler)))
    asyncio.run(lidarr.stop(5))
    assert calls == [("PUT", "/album/monitor"), ("GET", "/queue/details"), ("DELETE", "/queue/1"), ("DELETE", "/queue/2")]
