""""Made for you" mixes from Navidrome listening history + AudioMuse-AI audio similarity.

- Daily Mix 1..N: one mix per taste family (Pop, Dance & Electronic, Rock...), current
  favourites interleaved with similar tracks.
- Discover Weekly: never-played tracks similar to what you play most (changes on Monday).
- Release Radar: recent library additions from artists you listen to + releases you are
  missing (Deezer).
- On Repeat: what you have been looping in the last 30 days.
- Rediscover: tracks you played a lot and have not heard for more than 60 days.
- Extra users also get library playlists: decades, Dance, Most Played.

Tracks matched by the content exclusion rules are left out of everything.
"""
from __future__ import annotations

import json
import logging
import math
import os
import random
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timezone

from . import config, library, state
from .deezer import dz_sync

log = logging.getLogger("undertow.mixes")


def users() -> list[str]:
    s = config.get().mixes
    return s.users or [u for u in [library.default_user()] if u]


def default_user() -> str:
    return library.default_user()


def out_dir() -> str:
    return config.get().mixes.output_dir or str(config.DATA)


def out_path(user: str) -> str:
    """The default user's mixes go to mixes.json (historical name), the others to mixes-<user>.json."""
    return os.path.join(out_dir(), "mixes.json" if user == default_user() else f"mixes-{user}.json")


def family_of(genres: list[str]) -> str | None:
    g = " | ".join(x.lower() for x in genres)
    for f in config.get().mixes.families:
        if any(k.lower() in g for k in f.keywords if k):
            return f.name
    return None


def dance_family() -> str | None:
    return next((f.name for f in config.get().mixes.families if "dance" in [k.lower() for k in f.keywords]), None)


class Library:
    def __init__(self, user: str):
        cfg = config.get().mixes
        ex = cfg.exclusions
        c = library.connect()
        c.row_factory = sqlite3.Row
        cols = {r[1] for r in c.execute("pragma table_info(media_file)")}
        missing = "and coalesce(missing,0)=0" if "missing" in cols else ""
        self.tracks = {r["id"]: dict(r) for r in c.execute(
            f"select id,title,artist,artist_id,album,album_id,year,original_year,duration,size,created_at,release_date from media_file where 1=1 {missing}")}
        self.genres: dict[str, list[str]] = defaultdict(list)
        for mid, val in c.execute("select mt.media_file_id, t.tag_value from media_file_tags mt join tag t on t.id=mt.tag_id where t.tag_name='genre'"):
            self.genres[mid].append(val)
        self.user = user
        row = c.execute("select id from user where user_name=?", (user,)).fetchone()
        if not row:
            c.close()
            raise ValueError(f"Navidrome user {user!r} not found")
        uid = self.uid = row[0]
        # household popularity: plays of all users (for the "from your library" playlists)
        self.pop = Counter()
        for m, n in c.execute("select item_id, sum(play_count) from annotation where item_type='media_file' and play_count>0 group by item_id"):
            self.pop[m] = n or 0
        self.scrobbles = [(m, ts) for m, ts in c.execute("select media_file_id, submission_time from scrobbles where user_id=?", (uid,)) if m in self.tracks]
        self.starred = {r[0] for r in c.execute("select item_id from annotation where user_id=? and item_type='media_file' and starred", (uid,))}

        excl: set[str] = set()
        self.excluded_words = [w.lower() for w in ex.words if w.strip()] if ex.enabled else []
        if ex.enabled:
            ex_users = {u.lower() for u in ex.users}
            ex_pls = {p.strip().lower() for p in ex.playlists}
            ex_genres = [g.lower() for g in ex.genres if g.strip()]
            if ex_users or ex_pls:
                for mid, pname, owner in c.execute("""select pt.media_file_id, p.name, u.user_name from playlist_tracks pt
                                                     join playlist p on p.id=pt.playlist_id join user u on u.id=p.owner_id"""):
                    if (owner or "").lower() in ex_users or (pname or "").strip().lower() in ex_pls:
                        excl.add(mid)
            if self.excluded_words:
                excl |= {m for m, t in self.tracks.items()
                         if any(w in f"{t['artist']} {t['album']}".lower() for w in self.excluded_words)}
            if ex_genres:
                excl |= {m for m, gs in self.genres.items() if any(k in g.lower() for g in gs for k in ex_genres)}
        c.close()
        by_artist = defaultdict(list)
        for m, t in self.tracks.items():
            by_artist[t["artist_id"]].append(m)
        # the whole artist is excluded when enough of their tracks are
        share = ex.artist_share
        ex_artists = {a for a, ms in by_artist.items() if excl and sum(m in excl for m in ms) >= max(1, len(ms) * share)}
        self.excluded = excl | {m for a in ex_artists for m in by_artist[a]}
        self.excluded_artist_names = {self.tracks[by_artist[a][0]]["artist"].lower() for a in ex_artists}
        self.excluded_artist_ids = set(ex_artists)
        by_album = defaultdict(list)
        for m, t in self.tracks.items():
            by_album[t["album_id"]].append(m)
        # album excluded if at least half its tracks are: the app hides it from shortcuts and home rows
        self.excluded_album_ids = {a for a, ms in by_album.items() if sum(m in self.excluded for m in ms) * 2 >= len(ms)} if self.excluded else set()

    def ok(self, mid: str) -> bool:
        return mid in self.tracks and mid not in self.excluded

    def seasonal(self, mid: str) -> bool:
        t = self.tracks[mid]
        s = f"{t['title']} {t['album']} {' '.join(self.genres.get(mid, []))}".lower()
        return any(w.lower() in s for w in config.get().mixes.seasonal_words)

    def _index_songs(self):
        """Per song: copies in the library (single, album, compilations = how much of a hit it is) and the
        oldest year among the copies (compilations carry the compilation's year, not the song's)."""
        self._copies, self._first_year = Counter(), {}
        for m, t in self.tracks.items():
            k = self.song_key(m)
            self._copies[k] += 1
            y = t["original_year"] or t["year"] or 0
            if y > 1900 and (k not in self._first_year or y < self._first_year[k]):
                self._first_year[k] = y

    def year(self, mid: str) -> int:
        if not hasattr(self, "_copies"):
            self._index_songs()
        return self._first_year.get(self.song_key(mid), 0)

    def copies(self, mid: str) -> int:
        if not hasattr(self, "_copies"):
            self._index_songs()
        return self._copies[self.song_key(mid)]

    def song_key(self, mid: str) -> tuple:
        """Same song on different albums (single, compilation, exported playlist) = one entry."""
        t = self.tracks[mid]
        title = re.sub(r"\s*[(\[].*$", "", t["title"] or "").strip().lower()
        return (t["artist"].split(" • ")[0].lower(), title)


def similar(mid: str, n: int = 10) -> list[tuple[str, float]] | None:
    """Tracks that sound like `mid`; None if AudioMuse did not answer."""
    s = config.get().mixes
    if not s.audiomuse_url:
        return []
    url = f"{s.audiomuse_url.rstrip('/')}/api/similar_tracks?" + urllib.parse.urlencode({"item_id": mid, "n": n, "eliminate_duplicates": "true"})
    headers = {"Authorization": f"Bearer {s.audiomuse_token}"} if s.audiomuse_token else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
            return [(x["item_id"], float(x.get("distance") or 0)) for x in json.load(r)]
    except Exception as e:  # noqa: BLE001
        log.warning("audiomuse %s: %s", mid, e)
        # 400 and 404 are answers: a track it has not analysed
        return [] if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404) else None


def _last_mix(user: str, key: str) -> dict | None:
    try:
        with open(out_path(user)) as f:
            return next((m for m in json.load(f)["mixes"] if m["key"] == key), None)
    except (OSError, ValueError, KeyError):
        return None


def cap_per_artist(ids, lib, cap):
    seen, out = Counter(), []
    for m in ids:
        a = lib.tracks[m]["artist_id"]
        if seen[a] < cap:
            seen[a] += 1
            out.append(m)
    return out


def describe(ids, lib, n=3):
    arts = [a for a, _ in Counter(lib.tracks[m]["artist"].split(" • ")[0] for m in ids).most_common(n)]
    return ", ".join(arts) + (" and more" if len(arts) == n else "")


def dedupe(ids, lib):
    seen, out = set(), []
    for m in ids:
        k = lib.song_key(m)
        if k not in seen:
            seen.add(k)
            out.append(m)
    return out


def build_all() -> dict:
    """Mixes for every configured user; returns the default user's."""
    first = None
    for u in users():
        try:
            r = build(u)
            first = first or r
        except Exception:  # noqa: BLE001
            log.exception("mixes %s", u)
    state.put("mixes_last_build", {"at": int(time.time()), "users": users(), "ok": first is not None})
    return first if first is not None else build(default_user())


def build(user: str | None = None) -> dict:
    cfg = config.get().mixes
    user = user or default_user()
    t0 = time.time()
    lib = Library(user)
    now = time.time()
    rng = random.Random(date.today().isoformat())          # same mix all day long
    week_rng = random.Random(date.today().strftime("%G-W%V"))

    plays, recent30, last = Counter(), Counter(), {}
    weight = defaultdict(float)
    for m, ts in lib.scrobbles:
        if not lib.ok(m):
            continue
        plays[m] += 1
        age = (now - ts) / 86400
        weight[m] += math.exp(-age / 45)
        if age <= 30:
            recent30[m] += 1
        last[m] = max(last.get(m, 0), ts)
    for m in lib.starred:
        if lib.ok(m):
            weight[m] += 1.5
    top = [m for m, _ in sorted(weight.items(), key=lambda x: -x[1])]
    cache: dict[str, list[tuple[str, float]]] = {}
    failures = 0                                           # in a row

    def sim(m, n=10):
        nonlocal failures
        if m not in cache:
            # after 3 failures AudioMuse is down: do not wait for the timeout of every track
            r = similar(m, n) if failures < 3 else None
            if failures < 3:
                failures = failures + 1 if r is None else 0
            cache[m] = [(s, d) for s, d in r or [] if lib.ok(s)]
        return cache[m]

    mixes = []

    # ---- Daily Mix: one taste family per mix
    if cfg.daily_mix_count:
        fam_tracks = defaultdict(list)
        for m in top[:400]:
            f = family_of(lib.genres.get(m, []))
            if f:
                fam_tracks[f].append(m)
        families = sorted(fam_tracks, key=lambda f: -sum(weight[m] for m in fam_tracks[f]))
        families = [f for f in families if len(fam_tracks[f]) >= 6][:cfg.daily_mix_count]
        for i, fam in enumerate(families, 1):
            seeds = fam_tracks[fam][:14]
            fresh = []
            for s in seeds[:8]:
                fresh += [x for x, _ in sim(s, 8) if plays[x] <= 2 and x not in seeds]
            fresh = list(dict.fromkeys(fresh))
            rng.shuffle(fresh)
            fav = seeds[:]
            rng.shuffle(fav)
            ids, a, b = [], 0, 0
            while len(ids) < 50 and (a < len(fav) or b < len(fresh)):   # 1 favourite every 2 new ones
                if a < len(fav):
                    ids.append(fav[a]); a += 1
                for _ in range(2):
                    if b < len(fresh):
                        ids.append(fresh[b]); b += 1
            ids = cap_per_artist(list(dict.fromkeys(ids)), lib, 4)[:40]
            mixes.append({"key": f"daily_{i}", "title": f"Daily Mix {i}", "family": fam,
                          "subtitle": f"{fam} · {describe(ids, lib)}", "track_ids": ids})

    # ---- Discover Weekly: never played, similar to favourites
    if cfg.discover_weekly:
        score = Counter()
        for s in top[:25]:
            for x, d in sim(s, 15):
                if plays[x] == 0 and x not in lib.starred:
                    score[x] += 1.0 / (1 + d)
        disc = [m for m, _ in score.most_common(200)]
        week_rng.shuffle(disc)
        disc = sorted(disc, key=lambda m: -score[m])
        disc = cap_per_artist(disc, lib, 2)[:30]
        if failures >= 3 and (old := _last_mix(user, "discover_weekly")):
            disc = [m for m in old["track_ids"] if lib.ok(m)]      # AudioMuse is down: keep the last one
        mixes.append({"key": "discover_weekly", "title": "Discover Weekly",
                      "subtitle": "New tracks for you, every Monday", "track_ids": disc})

    # ---- Release Radar: recent library additions from artists you listen to
    if cfg.release_radar:
        fav_artists = Counter()
        for m in top[:300]:
            fav_artists[lib.tracks[m]["artist_id"]] += weight[m]
        cutoff = datetime.fromtimestamp(now - 30 * 86400, tz=timezone.utc).isoformat()
        radar = defaultdict(list)
        for m, t in lib.tracks.items():
            if lib.ok(m) and (t["created_at"] or "") >= cutoff and t["artist_id"] in fav_artists:
                radar[t["album_id"]].append(m)
        rr = []
        for alb, ms in sorted(radar.items(), key=lambda kv: -fav_artists[lib.tracks[kv[1][0]]["artist_id"]]):
            rr += sorted(ms, key=lambda m: plays[m])[:2]
        rr = rr[:30]
        top_artist_names = []
        for a, _ in fav_artists.most_common(25):
            name = next((t["artist"] for t in lib.tracks.values() if t["artist_id"] == a), None)
            if name:
                top_artist_names.append(name.split(" • ")[0])
        missing = missing_releases(top_artist_names, lib) \
            if cfg.release_radar_missing and config.get().metadata.deezer_enabled else []
        mixes.append({"key": "release_radar", "title": "Release Radar",
                      "subtitle": "New from the artists you listen to", "track_ids": rr, "missing": missing})

    # ---- On Repeat and Rediscover
    if cfg.on_repeat:
        rep = [m for m, n in recent30.most_common(60) if n >= 2][:30]
        mixes.append({"key": "on_repeat", "title": "On Repeat",
                      "subtitle": "The songs you can't stop playing", "track_ids": rep})
    if cfg.rediscover:
        old = [m for m in plays if plays[m] >= 4 and now - last[m] > 60 * 86400]
        old = cap_per_artist(sorted(old, key=lambda m: -plays[m]), lib, 3)[:30]
        mixes.append({"key": "rediscover", "title": "Rediscover",
                      "subtitle": "You used to play these a lot, it's been a while", "track_ids": old})

    if user.lower() in {u.lower() for u in cfg.extra_users}:
        mixes += extra_playlists(lib, plays, weight, week_rng)

    excluded = {"albums": sorted(lib.excluded_album_ids), "artists": sorted(lib.excluded_artist_ids), "tracks": sorted(lib.excluded)}
    out = {"generated_at": int(now), "user": user,
           "mixes": [m for m in mixes if len(m["track_ids"]) >= 5 or m.get("missing")],
           "excluded": excluded,
           "kids": excluded,   # deprecated alias of "excluded", kept for older app builds
           "stats": {"scrobbles": len(lib.scrobbles), "excluded": len(lib.excluded),
                     "kids_excluded": len(lib.excluded), "seconds": round(time.time() - t0, 1)}}
    dest = out_path(user)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = f"{dest}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, dest)
    log.info("mixes %s: %s", user, [(m["title"], len(m["track_ids"])) for m in out["mixes"]])
    return out


def extra_playlists(lib: Library, plays: Counter, weight: dict, rng: random.Random) -> list[dict]:
    """Library playlists: decades, dance, most played. First what you play, then what the household
    plays most, then the rest; they change every week. No excluded or seasonal tracks."""
    cfg = config.get().mixes
    pool = [m for m in lib.tracks if lib.ok(m) and not lib.seasonal(m)]
    maxw = max(weight.values(), default=1) or 1
    odd = re.compile(r"\b(live|interview|intervista|intro|outro|demo|karaoke|instrumental|instra|dub|skit|commentary)\b", re.I)
    not_songs = ("classica", "classical", "colonne sonore", "soundtrack", "score")
    dance_fam = dance_family()

    def proper(m):
        t = lib.tracks[m]
        return not odd.search(f"{t['title']} {t['album']}") and (t["duration"] or 0) >= 100 \
            and not any(g.lower() in not_songs for g in lib.genres.get(m, []))

    remix = re.compile(r"\b(remix|mix|edit|rework|version|sped up|slowed)\b", re.I)

    def is_dance(m):
        gs = " | ".join(lib.genres.get(m, [])).lower()
        return dance_fam is not None and family_of(lib.genres.get(m, [])) == dance_fam \
            and not any(k in gs for k in ("rock", "metal", "grunge", "punk"))

    def score(m):
        # your plays, then household plays, then how much of a hit it is (copies in compilations/playlists)
        return 3 * weight.get(m, 0) / maxw + math.log1p(lib.pop[m]) / 2 + math.log(lib.copies(m)) + rng.random() * 0.4

    def score_original(m):
        return score(m) - (1 if remix.search(lib.tracks[m]["title"] or "") else 0)

    def pick(cands, n=50, cap=2, key=None):
        ids = dedupe(sorted(cands, key=lambda m: -(key or score)(m)), lib)
        ids = cap_per_artist(ids, lib, cap)[:n]
        rng.shuffle(ids)
        return ids

    out = []
    if cfg.decades:
        for start, title in ((1980, "80s"), (1990, "90s"), (2000, "2000s")):
            ids = pick([m for m in pool if start <= lib.year(m) < start + 10 and proper(m)], key=score_original)
            out.append({"key": f"decade_{start}", "title": title,
                        "subtitle": f"{title} · {describe(ids, lib)}", "track_ids": ids})
    if cfg.dance:
        dance = pick([m for m in pool if is_dance(m) and proper(m)], cap=3)
        out.append({"key": "dance", "title": "Dance", "subtitle": f"Dance · {describe(dance, lib)}", "track_ids": dance})
    if cfg.most_played:
        top = [m for m, _ in plays.most_common(400) if not lib.seasonal(m) and lib.ok(m)]
        top = cap_per_artist(dedupe(top, lib), lib, 6)[:50]
        out.append({"key": "most_played", "title": "Most Played",
                    "subtitle": "The songs you play the most", "track_ids": top})
    return out


def missing_releases(artists: list[str], lib: Library) -> list[dict]:
    """Albums released in the last 45 days (Deezer) by favourite artists that are not in the library."""
    have = {(t["artist"].lower(), (t["album"] or "").lower()) for t in lib.tracks.values()}
    have_albums = {a for _, a in have}
    cutoff = date.fromordinal(date.today().toordinal() - 45).isoformat()
    words = lib.excluded_words
    out = []
    for name in artists:
        if name.lower() in lib.excluded_artist_names or any(w in name.lower() for w in words):
            continue
        try:
            hits = dz_sync("/search/artist", q=name, limit=1).get("data", [])
            if not hits or hits[0]["name"].lower() != name.lower():
                continue
            albums = dz_sync(f"/artist/{hits[0]['id']}/albums", limit=10).get("data", [])
            for a in albums:
                if (a.get("release_date") or "") >= cutoff and a["title"].lower() not in have_albums \
                        and not any(w in a["title"].lower() for w in words):
                    out.append({"deezer_id": a["id"], "title": a["title"], "artist": hits[0]["name"],
                                "release_date": a["release_date"], "type": a.get("record_type"),
                                "cover": a.get("cover_xl") or a.get("cover_big")})
        except Exception as e:  # noqa: BLE001
            log.warning("deezer %s: %s", name, e)
        time.sleep(0.2)
    out.sort(key=lambda x: x["release_date"], reverse=True)
    return out[:20]


def test_audiomuse() -> tuple[bool, str]:
    s = config.get().mixes
    if not s.audiomuse_url:
        return False, "URL not set"
    try:
        c = library.connect()
        row = c.execute("select id from media_file limit 1").fetchone()
        c.close()
    except Exception:  # noqa: BLE001
        row = None
    url = f"{s.audiomuse_url.rstrip('/')}/api/similar_tracks?" + urllib.parse.urlencode({"item_id": row[0] if row else "x", "n": 1})
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {s.audiomuse_token}"} if s.audiomuse_token else {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return True, f"AudioMuse-AI answered (HTTP {r.status})"
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, f"token rejected (HTTP {e.code})"
        return e.code < 500, f"AudioMuse-AI reachable, HTTP {e.code} for a sample track"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:200]
