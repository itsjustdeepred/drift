"""Synced lyrics from LRCLIB, written as a sidecar `.lrc` next to the audio file.

Why a sidecar and not tags: Navidrome resolves external lyric files on the fly when a client
calls getLyricsBySongId, so no rescan is needed and the audio files are never touched.

Rules (learned the hard way on a ~50k track library):
- /api/get with exact title, artist, album and duration first; it only matches about half
  of a library. Then clean the title of service parentheses - (Remastered), (Radio Edit),
  (feat. ...) - and fall back to /api/search: about 80%.
- Duration tolerance (default 8 s) keeps a 6-minute remix from taking the 3-minute
  original's lyrics.
- Instrumental/karaoke tracks are skipped BEFORE searching: cleaning the title removes the
  very parenthesis that marks them, and they would get the sung version's lyrics.
- LRCLIB answers 400 for durations outside 1-3600 s: that counts as "no result", like 404.
- Validate the content, not the label: LRCLIB sometimes puts unsynced text in
  `syncedLyrics`. A result counts as synced only with >= 3 timestamps and the last one
  within the track duration. A `.lrc` without timestamps is worse than nothing.
- Never overwrite an existing `.lrc`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

import httpx

from . import NAME, PROJECT_URL, VERSION, config, state
from .jobs import progress

log = logging.getLogger("undertow.lyrics")

UA = f"Undertow/{VERSION} (+{PROJECT_URL})"
AUDIO = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aiff", ".webm")

# "service" parentheses: they change mastering or cut, not the sung text
PARENS = re.compile(
    r"\s*[\(\[][^\)\]]*"
    r"(remaster|remix|version|live|edit|mix|acoustic|instrumental|feat\.|ft\.|"
    r"radio|extended|bonus|deluxe|mono|stereo|explicit|clean|cover|vip)"
    r"[^\)\]]*[\)\]]",
    re.I,
)
TAIL = re.compile(r"\s*-\s*(remaster|live|radio edit|single version|mono|stereo).*$", re.I)
INSTRUMENTAL = re.compile(r"(instrumental|strumentale|karaoke|off vocal|\(inst\.?\)|backing track)", re.I)
# hundredths are optional: some sources write just [01:23]
TIMESTAMP = re.compile(r"^\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")


class LrclibError(RuntimeError):
    pass


# ------------------------------------------------------------------ pure helpers

def clean_title(t: str) -> str:
    t = PARENS.sub("", t or "")
    t = TAIL.sub("", t)
    return t.strip(" -_")


def main_artist(a: str) -> str:
    # Navidrome joins multiple artists with "•"; LRCLIB indexes the first one
    return re.split(r"\s*[•/;]\s*|\s+(?:feat\.|ft\.|&)\s+", a or "", maxsplit=1)[0].strip()


def compare_key(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s)


def is_instrumental(title: str, album: str = "") -> bool:
    return bool(INSTRUMENTAL.search(title or "") or INSTRUMENTAL.search(album or ""))


def timestamps(text: str) -> list[float]:
    out = []
    for line in (text or "").splitlines():
        m = TIMESTAMP.match(line.strip())
        if m:
            out.append(int(m.group(1)) * 60 + int(m.group(2)) + float("0." + (m.group(3) or "0")))
    return out


def valid_synced(text: str | None, duration: float) -> bool:
    """>= 3 timestamps and the last one within the track (2 s of rounding slack)."""
    ts = timestamps(text or "")
    if len(ts) < 3:
        return False
    return not duration or max(ts) <= duration + 2


# ------------------------------------------------------------------ LRCLIB client

_rate_lock = threading.Lock()
_last_call = [0.0]


def _get(path: str, params: dict):
    """GET to LRCLIB with the global pause. None on 404 and 400 (400 = duration outside 1-3600 s)."""
    s = config.get().lyrics
    with _rate_lock:
        wait = s.pause_seconds - (time.monotonic() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()
    try:
        r = httpx.get(f"{s.lrclib_url.rstrip('/')}{path}", params=params, timeout=15, headers={"User-Agent": UA})
    except httpx.HTTPError as e:
        raise LrclibError(str(e)) from e
    if r.status_code in (400, 404):
        return None
    if r.status_code != 200:
        raise LrclibError(f"HTTP {r.status_code}")
    return r.json()


def find(title: str, artist: str, album: str, duration: float) -> tuple[str | None, str | None]:
    """(synced lyrics, plain lyrics) - each None when not found. Raises LrclibError on transport errors."""
    tol = config.get().lyrics.duration_tolerance
    plain = None
    if 1 <= duration <= 3600:
        d = _get("/api/get", {"track_name": title, "artist_name": artist, "album_name": album or "",
                              "duration": int(round(duration))})
        if d and not d.get("instrumental"):
            if valid_synced(d.get("syncedLyrics"), duration):
                return d["syncedLyrics"], d.get("plainLyrics")
            plain = d.get("plainLyrics") or None

    t, a = clean_title(title), main_artist(artist)
    if not t or not a:
        return None, plain
    res = _get("/api/search", {"track_name": t, "artist_name": a}) or []
    want = compare_key(t)
    for r in res if isinstance(res, list) else []:
        if r.get("instrumental"):
            continue
        if duration and abs((r.get("duration") or 0) - duration) > tol:
            continue
        # LRCLIB search is generous: the returned title must resemble the one asked for
        got = compare_key(r.get("trackName"))
        if want not in got and got not in want:
            continue
        if valid_synced(r.get("syncedLyrics"), duration):
            return r["syncedLyrics"], r.get("plainLyrics")
        plain = plain or r.get("plainLyrics") or None
    return None, plain


def _write(path: Path, text: str):
    """Atomic: an interruption must not leave a truncated file that looks like done work."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.rstrip("\n") + "\n")
    os.replace(tmp, path)


def lrc_path(audio: Path) -> Path:
    return audio.with_name(audio.stem + ".lrc")


def write_for(audio: Path, title: str, artist: str, album: str, duration: float) -> str:
    """Fetch and write lyrics for one file. Returns synced | plain | exists | instrumental | none."""
    lrc = lrc_path(audio)
    if lrc.exists():
        return "exists"
    if is_instrumental(title, album):
        return "instrumental"
    synced, plain = find(title, artist, album, duration)
    if synced:
        _write(lrc, synced)
        return "synced"
    txt = audio.with_name(audio.stem + ".txt")
    if plain and config.get().lyrics.write_plain_txt and not txt.exists():
        _write(txt, plain)
        return "plain"
    return "none"


def read_tags(path: Path) -> tuple[str, str, str, float]:
    import mutagen
    f = mutagen.File(path, easy=True)
    if f is None:
        return "", "", "", 0.0
    g = lambda k: (f.get(k) or [""])[0] if f.tags is not None else ""  # noqa: E731
    return g("title"), g("artist"), g("album"), float(getattr(f.info, "length", 0) or 0)


# ------------------------------------------------------------------ after downloads

async def for_track(job: dict, audio: Path, meta: dict) -> str | None:
    """Lyrics for a just-downloaded single track. Never raises."""
    if not config.get().lyrics.enabled or "lrclib" not in config.get().lyrics.providers:
        return None
    progress(job, None, code="lyrics_fetching")
    try:
        res = await asyncio.to_thread(write_for, audio, meta["title"], meta["artist"], meta.get("album") or "",
                                      float(meta.get("duration") or 0))
    except Exception as e:  # noqa: BLE001
        log.warning("lyrics %s - %s: %s", meta["artist"], meta["title"], e)
        res = "error"
    job["lyrics"] = res
    return res


async def for_files(job: dict | None, paths: list[Path]) -> dict:
    """Lyrics for album tracks (tags read from the files). Never raises."""
    counts: dict[str, int] = {}
    if not config.get().lyrics.enabled:
        return counts
    progress(job, None, code="lyrics_fetching")
    for p in paths:
        try:
            if not p.is_file():
                counts["missing_file"] = counts.get("missing_file", 0) + 1
                continue
            title, artist, album, dur = await asyncio.to_thread(read_tags, p)
            res = await asyncio.to_thread(write_for, p, title, artist, album, dur) if title and artist else "none"
        except Exception as e:  # noqa: BLE001
            log.warning("lyrics %s: %s", p.name, e)
            res = "error"
        counts[res] = counts.get(res, 0) + 1
    if counts.get("missing_file"):
        log.warning("lyrics: %d album files not found locally (check Lidarr path mapping)", counts["missing_file"])
    if job is not None:
        job["lyrics"] = counts
    return counts


# ------------------------------------------------------------------ on demand (clients)

_od_locks: dict[str, asyncio.Lock] = {}
_od_misses_lock = threading.Lock()


def _od_file() -> Path:
    return config.DATA / "lyrics_ondemand_misses.json"


def _od_misses() -> dict:
    try:
        return json.loads(_od_file().read_text())
    except (OSError, ValueError):
        return {}


def _od_remember(song_id: str, drop: bool = False):
    with _od_misses_lock:
        d = _od_misses()
        ttl = config.get().lyrics.on_demand_negative_cache_days * 86400
        now = time.time()
        d = {k: v for k, v in d.items() if now - v < ttl}   # prune expired entries
        if drop:
            d.pop(song_id, None)
        else:
            d[song_id] = now
        config.DATA.mkdir(parents=True, exist_ok=True)
        tmp = _od_file().with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(_od_file())


def _lines(p: Path) -> int:
    try:
        return len(timestamps(p.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return 0


def _fetch_song(song_id: str) -> dict:
    from . import library
    row = library.song_row(song_id)
    if row is None:
        return {"status": "error", "synced": False, "lines": 0, "message": "song not found in the Navidrome database"}
    audio, title, artist, album, dur = row
    lrc = lrc_path(audio)
    if lrc.exists():
        return {"status": "exists", "synced": _lines(lrc) >= 3, "lines": _lines(lrc)}
    if is_instrumental(title, album):
        return {"status": "instrumental", "synced": False, "lines": 0}
    ttl = config.get().lyrics.on_demand_negative_cache_days * 86400
    seen = _od_misses().get(song_id)
    if seen and time.time() - seen < ttl:
        return {"status": "not_found", "synced": False, "lines": 0, "cached": True}
    if not audio.parent.is_dir():
        return {"status": "error", "synced": False, "lines": 0, "message": "audio folder not found locally (check library path mapping)"}
    try:
        res = write_for(audio, title, artist, album, dur)
    except (LrclibError, OSError) as e:
        return {"status": "error", "synced": False, "lines": 0, "message": str(e)[:200]}
    if res == "synced":
        return {"status": "found", "synced": True, "lines": _lines(lrc)}
    if res == "exists":
        return {"status": "exists", "synced": _lines(lrc) >= 3, "lines": _lines(lrc)}
    if res == "instrumental":
        return {"status": "instrumental", "synced": False, "lines": 0}
    _od_remember(song_id)
    return {"status": "not_found", "synced": False, "lines": 0, "plain_written": res == "plain"}


async def fetch_song(song_id: str) -> dict:
    """On-demand lyrics for one Navidrome song; concurrent calls for the same song share one lookup."""
    lock = _od_locks.setdefault(song_id, asyncio.Lock())
    try:
        async with lock:
            return await asyncio.to_thread(_fetch_song, song_id)
    finally:
        if not lock.locked() and _od_locks.get(song_id) is lock:
            _od_locks.pop(song_id, None)


# ------------------------------------------------------------------ backfill

STATUS: dict = {"running": False}
_bf_lock = threading.Lock()


def _misses_file() -> Path:
    return config.DATA / "lyrics_misses.json"


def backfill(limit: int | None = None) -> dict:
    """Look for lyrics for library tracks without a .lrc. Blocking: run it in a thread."""
    from . import library
    if not _bf_lock.acquire(blocking=False):
        return STATUS
    s = config.get().lyrics
    limit = limit or s.backfill_limit
    st = {"running": True, "started": int(time.time()), "finished": None, "examined": 0, "written": 0,
          "plain": 0, "not_found": 0, "skipped_instrumental": 0, "errors": 0, "stopped": None, "limit": limit}
    STATUS.clear()
    STATUS.update(st)
    try:
        try:
            misses = json.loads(_misses_file().read_text())
        except (OSError, ValueError):
            misses = {}
        retry = s.retry_after_days * 86400
        now = time.time()
        in_a_row = 0
        for audio, title, artist, album, dur in library.iter_tracks():
            if STATUS["examined"] >= limit:
                break
            if audio.suffix.lower() not in AUDIO:
                continue
            key = str(audio)
            if key in misses and now - misses[key] < retry:
                continue
            if lrc_path(audio).exists():
                continue
            if is_instrumental(title, album):
                STATUS["skipped_instrumental"] += 1
                continue
            if not audio.parent.is_dir():
                continue
            STATUS["examined"] += 1
            try:
                res = write_for(audio, title, artist, album, dur)
                in_a_row = 0
            except (LrclibError, OSError) as e:
                STATUS["errors"] += 1
                in_a_row += 1
                log.warning("lyrics backfill %s - %s: %s", artist, title, e)
                # LRCLIB down or rate limiting us: no point insisting for hours
                if in_a_row >= 10:
                    STATUS["stopped"] = "10 failed requests in a row"
                    log.error("lyrics backfill: 10 failed requests in a row, stopping")
                    break
                continue
            if res == "synced":
                STATUS["written"] += 1
            elif res == "plain":
                STATUS["plain"] += 1
                misses[key] = now
            elif res == "none":
                STATUS["not_found"] += 1
                misses[key] = now
        tmp = _misses_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(misses))
        tmp.replace(_misses_file())
    except Exception as e:  # noqa: BLE001
        log.exception("lyrics backfill")
        STATUS["stopped"] = str(e)[:300]
    finally:
        STATUS["running"] = False
        STATUS["finished"] = int(time.time())
        state.put("lyrics_last_backfill", {k: v for k, v in STATUS.items() if k != "running"})
        log.info("lyrics backfill: %s", {k: v for k, v in STATUS.items() if k not in ("running",)})
        _bf_lock.release()
    return dict(STATUS)


def status() -> dict:
    s = config.get().lyrics
    return {"enabled": s.enabled, "backfill_enabled": s.backfill_enabled, "backfill_hour": s.backfill_hour,
            "current": dict(STATUS), "last": state.load().get("lyrics_last_backfill")}


def test() -> tuple[bool, str]:
    synced, _ = find("Bohemian Rhapsody", "Queen", "A Night at the Opera", 354)
    return (True, f"{NAME} can reach LRCLIB (sample lookup: {'synced lyrics found' if synced else 'no synced lyrics'})")
