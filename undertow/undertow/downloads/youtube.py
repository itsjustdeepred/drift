"""YouTube Music via yt-dlp: pick the right video for a track, download its audio, self-update."""
from __future__ import annotations

import importlib
import logging
import os
import site
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from urllib.parse import quote

from .. import config
from ..jobs import check, progress
from ..util import is_variant, place, tokens_match, withext

log = logging.getLogger("undertow.youtube")


def _base_opts() -> dict:
    yt = config.get().downloads.youtube
    opts = {"quiet": True, "noplaylist": True}
    if yt.cookies_file:
        if Path(yt.cookies_file).is_file():
            opts["cookiefile"] = yt.cookies_file
        else:
            log.warning("yt-dlp cookies file not found: %s", yt.cookies_file)
    return opts


def pick(meta: dict) -> str | None:
    """Video id of the best match for {artist, title, duration}, or None."""
    import yt_dlp
    tol = config.get().downloads.youtube.duration_tolerance
    q = f"{meta['artist']} {meta['title']}"
    opts = _base_opts() | {"extract_flat": True, "skip_download": True}
    cands = []
    lookups = 0
    with yt_dlp.YoutubeDL(opts) as y:
        for url in (f"https://music.youtube.com/search?q={quote(q)}#songs",
                    f"ytsearch8:{q} audio"):
            try:
                info = y.extract_info(url, download=False)
            except Exception as e:  # noqa: BLE001
                log.warning("yt search %s: %s", url, e)
                continue
            for e in (info.get("entries") or [])[:10]:
                if not e or not e.get("id"):
                    continue
                title = e.get("title") or ""
                if not tokens_match(meta["title"], title, 0.6):
                    continue
                d = e.get("duration") or 0
                who = " ".join(filter(None, [title, e.get("channel"), e.get("uploader")]))
                # YouTube Music sometimes omits the duration in search results: read it from the video (slow, so few)
                if not d and lookups < 5:
                    lookups += 1
                    try:
                        full = y.extract_info(f"https://music.youtube.com/watch?v={e['id']}", download=False, process=False)
                        d = full.get("duration") or 0
                        who = " ".join(filter(None, [who, full.get("channel"), " ".join(full.get("artists") or [])]))
                    except Exception as x:  # noqa: BLE001
                        log.warning("yt video %s: %s", e["id"], x)
                dd = abs(d - meta["duration"]) if d else 99
                if dd > tol:
                    continue
                # namesakes with the same duration exist: the right artist wins
                other_artist = not tokens_match(meta["artist"], who, 0.5)
                cands.append((other_artist, is_variant(meta["title"], title), dd, e["id"]))
            if cands:
                break
    cands.sort()
    return cands[0][3] if cands else None


def download(video_id: str, dest_stem: Path, job: dict | None = None) -> Path:
    """Download into a temporary folder and move the finished file to dest_stem + extension: a failed
    download or conversion must not leave anything in the library."""
    import yt_dlp
    yt = config.get().downloads.youtube
    config.DATA.mkdir(parents=True, exist_ok=True)

    def on_progress(d: dict):
        check(job)
        if d.get("status") == "downloading":
            progress(job, (d.get("downloaded_bytes") or 0) * 100 / (d.get("total_bytes") or d.get("total_bytes_estimate") or 1))

    with tempfile.TemporaryDirectory(prefix="yt-", dir=config.DATA) as tmp:
        opts = _base_opts() | {
            "format": yt.format,
            "outtmpl": f"{tmp}/audio.%(ext)s",
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": yt.codec}],
            "progress_hooks": [on_progress],
        }
        with yt_dlp.YoutubeDL(opts) as y:
            y.download([f"https://music.youtube.com/watch?v={video_id}"])
        check(job)      # stopped during the conversion: nothing goes into the library
        for ext in ("opus", "m4a", "webm", "mp3", "ogg", "flac"):
            p = Path(tmp) / f"audio.{ext}"
            if p.exists():
                return place(p, withext(dest_stem, "." + ext))
    raise RuntimeError("yt-dlp did not produce a file")


def version() -> str | None:
    try:
        import yt_dlp.version
        return yt_dlp.version.__version__
    except Exception:  # noqa: BLE001
        return None


def self_update() -> str | None:
    """Upgrade yt-dlp into <data>/pyuser (writable by a non-root container) and put it on sys.path."""
    base = config.DATA / "pyuser"
    before = version()
    env = dict(os.environ, PYTHONUSERBASE=str(base))
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "-q", "-U", "--disable-pip-version-check",
                            "yt-dlp[default]"], env=env, capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            log.warning("yt-dlp update failed: %s", (r.stderr or r.stdout).strip()[-300:])
    except Exception as e:  # noqa: BLE001
        log.warning("yt-dlp update failed: %s", e)
    usersite = sysconfig.get_path("purelib", f"{os.name}_user", vars={"userbase": str(base)})
    if usersite and Path(usersite).is_dir() and usersite not in sys.path:
        # before the system site-packages, like PYTHONUSERBASE would do at startup
        i = next((n for n, p in enumerate(sys.path) if "site-packages" in p or "dist-packages" in p), len(sys.path))
        sys.path.insert(i, usersite)
        site.addsitedir(usersite)
        importlib.invalidate_caches()
    # drop the loaded copy, so the next search or download imports the new one (one in progress keeps the old)
    for m in [m for m in sys.modules if m.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
        del sys.modules[m]
    v = version()
    if before and v != before:
        log.info("yt-dlp updated from %s", before)
    log.info("yt-dlp %s", v)
    return v
