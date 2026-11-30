"""Read-only access to Navidrome's SQLite database: paths, users, and the title index used
to match playlist tracks against the library."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from . import config
from .util import clean_title, norm


class LibraryUnavailable(RuntimeError):
    pass


def connect(path: str | None = None) -> sqlite3.Connection:
    db = path or config.get().library.navidrome_db
    if not Path(db).is_file():
        raise LibraryUnavailable(f"Navidrome database not found at {db}")
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)


def resolve(lib_root: str | None, rel: str) -> Path:
    """Local path of a file Navidrome knows as `rel` inside library root `lib_root`."""
    cfg = config.get().library
    full = rel if rel.startswith("/") else (f"{lib_root.rstrip('/')}/{rel}" if lib_root else None)
    if full:
        for m in sorted(cfg.path_mapping, key=lambda m: -len(m.navidrome_path)):
            np = m.navidrome_path.rstrip("/")
            if np and (full == np or full.startswith(np + "/")):
                return Path(m.local_path) / full[len(np):].lstrip("/")
    if rel.startswith("/"):
        return Path(rel)
    return Path(cfg.music_dir) / rel


def song_path(song_id: str) -> Path | None:
    c = connect()
    try:
        try:
            row = c.execute("select l.path, m.path from media_file m join library l on l.id=m.library_id where m.id=?",
                            (song_id,)).fetchone()
        except sqlite3.OperationalError:   # older Navidrome without the library table
            r = c.execute("select path from media_file where id=?", (song_id,)).fetchone()
            row = (None, r[0]) if r else None
    finally:
        c.close()
    return resolve(row[0], row[1]) if row else None


def song_row(song_id: str):
    """(local path, title, artist, album, duration) of one song, or None."""
    c = connect()
    try:
        try:
            r = c.execute("select l.path, m.path, m.title, m.artist, m.album, m.duration from media_file m "
                          "join library l on l.id=m.library_id where m.id=?", (song_id,)).fetchone()
        except sqlite3.OperationalError:
            r = c.execute("select null, path, title, artist, album, duration from media_file where id=?", (song_id,)).fetchone()
    finally:
        c.close()
    if not r:
        return None
    return resolve(r[0], r[1]), r[2] or "", r[3] or "", r[4] or "", float(r[5] or 0)


def iter_tracks():
    """(local path, title, artist, album, duration) for every present track."""
    c = connect()
    try:
        cols = {r[1] for r in c.execute("pragma table_info(media_file)")}
        missing = "and coalesce(m.missing,0)=0" if "missing" in cols else ""
        try:
            rows = c.execute(f"select l.path, m.path, m.title, m.artist, m.album, m.duration from media_file m "
                             f"join library l on l.id=m.library_id where m.duration > 0 {missing} order by m.path").fetchall()
        except sqlite3.OperationalError:
            rows = [(None, *r) for r in c.execute(
                f"select m.path, m.title, m.artist, m.album, m.duration from media_file m where m.duration > 0 {missing} order by m.path")]
    finally:
        c.close()
    for root, rel, title, artist, album, dur in rows:
        yield resolve(root, rel), title or "", artist or "", album or "", float(dur or 0)


def users() -> list[dict]:
    c = connect()
    try:
        return [{"name": n, "admin": bool(a)} for n, a in
                c.execute("select user_name, is_admin from user order by is_admin desc, created_at")]
    finally:
        c.close()


def default_user() -> str:
    """Configured default user, else the first mixes user, else the first admin in Navidrome."""
    s = config.get()
    if s.library.default_user:
        return s.library.default_user
    if s.mixes.users:
        return s.mixes.users[0]
    try:
        us = users()
        return us[0]["name"] if us else ""
    except Exception:  # noqa: BLE001
        return ""


# ------------------------------------------------------------------ matching index

_idx_lock = threading.Lock()
_idx: tuple[float, dict] | None = None


def index() -> dict:
    """normalised title -> [(id, normalised artists, duration)]; cached for library.match_cache_ttl seconds."""
    global _idx
    ttl = config.get().library.match_cache_ttl
    with _idx_lock:
        if _idx and time.time() - _idx[0] < ttl:
            return _idx[1]
        c = connect()
        idx: dict[str, list] = {}
        try:
            cols = {r[1] for r in c.execute("pragma table_info(media_file)")}
            missing = "where coalesce(missing,0)=0" if "missing" in cols else ""
            for mid, title, artist, aartist, dur in c.execute(
                    f"select id, title, artist, album_artist, duration from media_file {missing}"):
                key = clean_title(title)
                if key:      # an empty key would make unrelated tracks match each other
                    idx.setdefault(key, []).append((mid, norm(f"{artist} {aartist}"), dur or 0))
        finally:
            c.close()
        _idx = (time.time(), idx)
        return idx


def match(t: dict, lib: dict) -> str | None:
    """Library song id for a playlist track {title, artists, duration}, or None."""
    key = clean_title(t["title"])
    artists = [a for a in (norm(a) for a in t["artists"]) if a]
    if not key or not artists:      # nothing left to compare: never match on an empty key
        return None
    best = None
    for mid, art, dur in lib.get(key, []):
        if any(f" {a} " in f" {art} " for a in artists):
            if t.get("duration") and dur and abs(dur - t["duration"]) > 25:
                best = best or mid          # same song, different version: better than nothing
                continue
            return mid
    return best
