"""Write the mixes as native Navidrome playlists owned by a user.

For users who do not use Drift (or until they open it): the Subsonic API only creates
playlists owned by the caller and has no endpoint to change the owner, so this writes to
Navidrome's database directly, like native playlists created by hand. Run it with write
access to the database (usually as root on the host) after the nightly mixes:

    python nd_playlists.py [--db PATH] [--data DIR] [user ...]

Without users it uses `native_playlists.users` from config.json. Only playlists of the user
whose name starts with the configured prefix (default "Drift · ") are touched: existing ones
are updated in place (same id, so links and apps stay attached), new ones are created and
those no longer generated are deleted.

Standard library only, so it also runs with the host's Python outside the container.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sqlite3
import string
import sys
from datetime import datetime, timezone

ALPHABET = string.ascii_letters + string.digits
DEFAULT_PREFIX = "Drift · "


def new_id() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(22))


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + "+00:00"


def load_config(data: str) -> dict:
    try:
        with open(os.path.join(data, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def mixes_file(data: str, cfg: dict, user: str) -> str:
    out = (cfg.get("mixes") or {}).get("output_dir") or ""
    base = out if out and os.path.isdir(out) else data   # output_dir may be a container path
    per_user = os.path.join(base, f"mixes-{user}.json")
    if os.path.exists(per_user):
        return per_user
    default = os.path.join(base, "mixes.json")
    try:
        with open(default) as f:
            if json.load(f).get("user") == user:
                return default
    except (OSError, ValueError):
        pass
    return per_user


def write(db: str, path: str, user: str, prefix: str) -> None:
    with open(path) as f:
        mixes = [m for m in json.load(f)["mixes"] if m.get("track_ids")]
    if not mixes:
        print(f"{user}: no mixes, nothing touched")
        return
    c = sqlite3.connect(db, timeout=60)
    try:
        c.execute("pragma busy_timeout=60000")
        row = c.execute("select id from user where user_name=?", (user,)).fetchone()
        if not row:
            raise SystemExit(f"user {user} not found")
        uid = row[0]
        c.execute("begin immediate")
        existing = {name: pid for pid, name in c.execute(
            "select id, name from playlist where owner_id=? and name like ?", (uid, prefix.replace("%", r"\%") + "%"))
            if name.startswith(prefix)}
        wanted = set()
        for m in mixes:
            name = prefix + m["title"]
            wanted.add(name)
            ids = list(dict.fromkeys(m["track_ids"]))
            q = ",".join("?" * len(ids))
            info = {r[0]: (r[1] or 0, r[2] or 0) for r in c.execute(
                f"select id, duration, size from media_file where id in ({q})", ids)}
            ids = [i for i in ids if i in info]          # tracks removed from the library meanwhile
            dur = sum(info[i][0] for i in ids)
            size = sum(info[i][1] for i in ids)
            ts = now()
            pid = existing.get(name)
            if pid:
                c.execute("update playlist set comment=?, duration=?, song_count=?, size=?, updated_at=? where id=?",
                          (m.get("subtitle", ""), dur, len(ids), size, ts, pid))
                c.execute("delete from playlist_tracks where playlist_id=?", (pid,))
            else:
                pid = new_id()
                c.execute("""insert into playlist (id, name, comment, duration, song_count, public, created_at, updated_at,
                                                   path, sync, size, owner_id)
                             values (?, ?, ?, ?, ?, 0, ?, ?, '', 0, ?, ?)""",
                          (pid, name, m.get("subtitle", ""), dur, len(ids), ts, ts, size, uid))
            c.executemany("insert into playlist_tracks (id, playlist_id, media_file_id) values (?, ?, ?)",
                          [(n, pid, mid) for n, mid in enumerate(ids, 1)])
            print(f"{user}: {name} ({len(ids)} tracks){'' if name in existing else ' NEW'}")
        for name, pid in existing.items():
            if name not in wanted:
                c.execute("delete from playlist_tracks where playlist_id=?", (pid,))
                c.execute("delete from playlist where id=?", (pid,))
                print(f"{user}: {name} removed")
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Write Undertow mixes as native Navidrome playlists.")
    p.add_argument("users", nargs="*", help="Navidrome users (default: native_playlists.users from config.json)")
    p.add_argument("--db", help="writable Navidrome database (default: $NAVIDROME_DB_RW, then config)")
    p.add_argument("--data", help="Undertow data dir with config.json and mixes*.json "
                                  "(default: $UNDERTOW_DATA, $MIXES_DIR, $DATA_DIR, /data)")
    a = p.parse_args(argv)
    data = a.data or next((os.environ[k] for k in ("UNDERTOW_DATA", "MIXES_DIR", "DATA_DIR") if os.environ.get(k)), "/data")
    cfg = load_config(data)
    npl = cfg.get("native_playlists") or {}
    db = a.db or os.environ.get("NAVIDROME_DB_RW") or npl.get("navidrome_db_rw") \
        or (cfg.get("library") or {}).get("navidrome_db") or "/navidrome/navidrome.db"
    users = a.users or npl.get("users") or []
    if not users:
        print("no users given and native_playlists.users is empty", file=sys.stderr)
        return 2
    prefix = npl.get("prefix") or DEFAULT_PREFIX
    for u in users:
        write(db, mixes_file(data, cfg, u), u, prefix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
