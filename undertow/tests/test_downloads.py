import asyncio
from pathlib import Path

import pytest

from undertow import jobs
from undertow.downloads import pipeline, slskd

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
