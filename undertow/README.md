# Undertow

Undertow is the companion server for **Drift**, an Android Subsonic/Navidrome player. It runs
next to your [Navidrome](https://www.navidrome.org/) server and adds what a plain Subsonic
server lacks:

- **Search** the Deezer catalog (metadata only) and see what is missing from your library.
- **Download** missing tracks and albums from sources you enable: YouTube Music (yt-dlp),
  Soulseek (slskd, FLAC/320 upgrade of YouTube files) and Lidarr (whole albums).
- **Synced lyrics** from [LRCLIB](https://lrclib.net), written as `.lrc` files next to the
  audio: after every download, on demand from the app, and as an optional nightly backfill.
- **Waveforms** for the player's seek bar, computed with ffmpeg.
- **"Made for you" mixes**: Daily Mixes per genre family, Discover Weekly, Release Radar,
  On Repeat, Rediscover, plus library playlists (decades, Dance, Most Played), built from
  Navidrome listening history and [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI)
  similarity. Optionally written as native Navidrome playlists.
- **Editorial playlists and charts** from Spotify, Deezer and Last.fm, matched against your
  library, with bulk download of the missing tracks and **followed playlists** kept current.

Everything is configured from a web page at `/settings`.

> **Legal notice.** Use the download features only for music you have the right to
> download, and respect the terms of the services you enable. All download sources are
> **opt-in** and disabled in a fresh configuration.

Scrobbling is **not** Undertow's job: Navidrome forwards plays to Last.fm and ListenBrainz
itself (Navidrome settings → Personal).

## Quick start

```sh
cp .env.example .env                       # set UNDERTOW_TOKEN to a long random string
cp docker-compose.example.yml docker-compose.yml   # edit the volume paths
docker compose up -d --build
```

Open `http://<host>:8095/settings`, enter the token, then:

1. **Library**: check the Navidrome database path and music folder, press *Test Navidrome DB*
   (it also tells you whether the first file is found locally; if not, add a path mapping).
2. Enable the download sources you use and test them.
3. Save. Settings apply immediately; the few that need a restart are marked.

In the Drift app, set the Undertow URL and the same token.

### Volumes

| Container path | What |
|---|---|
| `/data` | `config.json`, jobs, caches, mixes. Must be writable by the container user. |
| `/music` | Your library. Singles are written below `<music>/<singles subfolder>`. |
| `/navidrome` | Navidrome's data folder (`navidrome.db`). Read-only is enough. |
| `/downloads` | slskd's download folder (only with Soulseek). |

The image runs as any uid (`user: "1000:1000"` in compose); ffmpeg is included.

### Environment (bootstrap only)

| Variable | Default | |
|---|---|---|
| `UNDERTOW_TOKEN` | – | API token (Bearer). Legacy name `DRIFT_TOKEN` is still read. |
| `UNDERTOW_DATA` | `/data` | Data folder. Legacy name `DATA_DIR` is still read. |
| `UNDERTOW_PORT` | `8095` | HTTP port. |
| `TZ` | UTC | Time zone of the daily schedules. |

## Settings

All settings live in `<data>/config.json` (written atomically, previous version kept as
`config.json.bak`). The file can also be edited by hand; it is re-read when it changes. If a hand edit
is not valid, the next save from the page or the app keeps it as `config.json.invalid`.

| Section | Keys |
|---|---|
| `server` | `cors_origins`, `log_level` (token/port: environment only) |
| `library` | `navidrome_db`, `navidrome_url`, `default_user`, `music_dir`, `path_mapping[{navidrome_path, local_path}]`, `singles_subdir`, `singles_template`, `match_cache_ttl` |
| `metadata` | `deezer_enabled`, `timeout` |
| `downloads` | `max_concurrent_tracks` |
| `downloads.youtube` | `enabled`, `format`, `codec`, `cookies_file`, `duration_tolerance`, `auto_update` (restart) |
| `downloads.slskd` | `enabled`, `url`, `api_key`, `downloads_dir`, `formats` (preference order), `min_bitrate`, `search_timeout`, `transfer_timeout`, `duration_tolerance`, `upgrade_after_youtube`, `max_concurrent` |
| `downloads.lidarr` | `enabled`, `url`, `api_key`, `root_folder`, `quality_profile_id`, `metadata_profile_id`, `path_mapping[{lidarr_path, local_path}]`, `give_up_hours` |
| `lyrics` | `enabled`, `providers` (`lrclib`), `lrclib_url`, `write_plain_txt`, `duration_tolerance`, `pause_seconds`, `backfill_enabled`, `backfill_hour`, `backfill_limit`, `retry_after_days`, `on_demand`, `on_demand_negative_cache_days` |
| `waveforms` | `enabled`, `bars`, `max_concurrent`, `cache_dir` |
| `mixes` | `enabled`, `users`, `extra_users`, `rebuild_hour`, `output_dir`, `daily_mix_count`, `discover_weekly`, `release_radar`, `release_radar_missing`, `on_repeat`, `rediscover`, `decades`, `dance`, `most_played`, `audiomuse_url`, `audiomuse_token`, `seasonal_words`, `families[{name, keywords}]` |
| `mixes.exclusions` (Advanced) | `enabled`, `users`, `playlists`, `genres`, `words`, `artist_share` |
| `native_playlists` | `users`, `prefix`, `navidrome_db_rw` |
| `playlists` | `providers{spotify, deezer, lastfm}`, `chart_country` (`auto` or ISO code), `include_global_charts`, `cache_ttl_hours`, `max_tracks`, `catalog[{key, title, playlists}]`, `follow_sync_enabled`, `follow_sync_hour` |
| `lastfm` | `api_key` |

Every field has a description on the settings page. Notes:

- **Path mapping.** Navidrome stores each file relative to its library root. Undertow joins
  `<library root>/<file path>` and applies the first matching `path_mapping` entry; without a
  match, relative paths are resolved against `music_dir` (so if Navidrome's library root is
  mounted as `/music`, nothing needs mapping).
- **Singles template**: fields `{artist} {title} {album} {album_artist} {year} {track}`;
  default `{album_artist}/{artist} - {title}`.
- **Download pipeline for a track**: YouTube (if enabled) → lyrics → Soulseek upgrade in the
  background (if enabled). YouTube disabled or no match → Soulseek directly. Nothing enabled →
  the job fails with `failed_no_source`.
- **Content exclusions** (off by default) keep matching tracks out of mixes and
  recommendations; the albums/artists concerned are reported to the app in `excluded`.
- **Catalog**: group `added` holds playlists added from the app; `charts` is reserved and
  built automatically. References are `spotify:<id>`, `deezer:<id>`, `lastfm:geo:<ISO>` or a
  pasted URL.

### First run on an existing deployment

When `config.json` does not exist, it is seeded from the environment variables of the old
single-file service, so nothing changes for an existing deployment: `MUSIC_DIR`,
`SINGLES_SUBDIR` (legacy default `Singoli`), `SLSKD_URL`, `SLSKD_API_KEY`, `SLSKD_DOWNLOADS`,
`SLSKD_UPGRADE`, `LIDARR_URL`, `LIDARR_API_KEY`, `NAVIDROME_DB`, `NAVIDROME_DB_RW`,
`NAVIDROME_USER`, `MIXES_USERS`, `MIXES_EXTRA_USERS`, `MIXES_FILE`, `AUDIOMUSE_URL`,
`AUDIOMUSE_API_TOKEN`, and for the exclusion rules `NAVIDROME_KIDS_USER`,
`NAVIDROME_KIDS_PLAYLISTS`, `NAVIDROME_KIDS_GENRES`, `NAVIDROME_KIDS_WORDS` (lists separated
by `|`), `MIXES_SEASONAL_WORDS`. `<data>/spotify_extra.json` goes into the `added` group.
YouTube is enabled (the old service always used it); slskd and Lidarr are enabled if their API
key was set. After the first start these variables are ignored and can be removed.

## Lyrics

Lyrics are written as `<audio file name>.lrc` (UTF-8) next to the audio file. Navidrome serves
sidecar lyric files immediately through `getLyricsBySongId`, without a rescan, so a client can
call `POST /lyrics/fetch/{song_id}` and then simply ask Navidrome again.

The LRCLIB rules: exact `/api/get` (title, artist, album, duration) first, then the cleaned
title (no `(Remastered)`, `(Radio Edit)`, `(feat. …)`…) via `/api/search`; ±8 s duration
tolerance; instrumental/karaoke tracks are skipped before searching; HTTP 400 (durations
outside 1–3600 s) and 404 mean "no result"; a result counts as synced only with ≥ 3 timestamps
and the last one within the track — a `.lrc` without timestamps is never written; an existing
`.lrc` is never overwritten. Plain lyrics can optionally be saved as `.txt`.

## Native Navidrome playlists

`nd_playlists.py` writes the mixes as playlists owned by a Navidrome user (named with the
`Drift · ` prefix; only those are touched). It needs write access to the database, so run it
on the host after the nightly mixes, e.g. from cron:

```sh
python3 nd_playlists.py --data /path/to/undertow/data --db /path/to/navidrome/navidrome.db alice bob
```

Without user arguments it uses `native_playlists.users`. Standard library only.
`NAVIDROME_DB_RW` and `MIXES_DIR` are still honoured.

## API

All endpoints except `/health` and `/settings` need `Authorization: Bearer <token>`.

### General

| Method & path | |
|---|---|
| `GET /health` | `{ok, name: "undertow", version}` |
| `GET /settings` | Settings page (HTML) |
| `GET /api/settings` | `{settings, schema, env}`; secrets masked as `••••abcd` |
| `PUT /api/settings` | Body `{settings}`; a masked secret means "unchanged". `422 {ok: false, errors: [{loc, msg}]}` on invalid values |
| `POST /api/settings/test/{service}` | `navidrome_db`, `slskd`, `lidarr`, `audiomuse`, `lastfm`, `lrclib`, `deezer`, `spotify`, `youtube` → `{ok, message}`. Optional body `{settings}` tests an unsaved draft |
| `GET /api/status` | Version, enabled features, last mixes build, last lyrics backfill, last follow sync, active jobs |

### Search and downloads

| Method & path | |
|---|---|
| `GET /search?q=&limit=15` | `{tracks: [{deezer_id, title, artist, album, album_id, duration, cover}], albums: [{deezer_id, title, artist, tracks, type, cover}]}` |
| `GET /album/{deezer_id}` | Album with `tracks` |
| `POST /download` | `{mode: "track"\|"album", deezer_id}` → job |
| `GET /jobs` | Last 50 jobs |
| `POST /jobs/{id}/cancel` | Stop a running job → job. Removes the Soulseek transfer; for an album, Lidarr drops the download and stops monitoring it |

A job: `{id, mode, deezer_id, title, artist, cover, state, code, detail, progress, quality,
path, lyrics, created, updated}`. `state` is one of `queued`, `searching`, `downloading`,
`upgrading` (already in the library, looking for a better file), `done`, `failed`. `detail` is
English text; **`code` is stable** and meant for translations:

| code | meaning |
|---|---|
| `queued` | Queued |
| `done_existing` | Already in the library |
| `yt_searching` | Searching YouTube Music |
| `yt_downloading` | Downloading from YouTube Music |
| `slskd_searching` | Searching Soulseek |
| `slskd_upgrade_searching` | Ready (YouTube file), looking for a better file on Soulseek |
| `slskd_queued_remote` | Soulseek: queued by the remote user |
| `slskd_downloading` | Soulseek: downloading |
| `lyrics_fetching` | Fetching lyrics |
| `lidarr_lookup` | Looking up the album on MusicBrainz |
| `lidarr_searching` | Lidarr is searching for the album |
| `lidarr_downloading` | Lidarr is downloading |
| `lidarr_importing` | Lidarr is importing |
| `lidarr_import_blocked` | Import blocked in Lidarr, manual import needed |
| `lidarr_waiting_source` | No source yet, Lidarr keeps retrying |
| `done` | Ready |
| `done_youtube_kept` | Ready; nothing better on Soulseek, the YouTube file stays |
| `done_upgrade_interrupted` | Ready; the Soulseek upgrade was interrupted by a restart |
| `failed_no_source` | No download source enabled |
| `failed_not_found` | Not found |
| `failed_lidarr_timeout` | Lidarr did not get the album in time |
| `failed_interrupted` | Interrupted by a restart |
| `failed_error` | Unexpected error (`detail` has the message) |
| `cancelled` | Stopped with `POST /jobs/{id}/cancel` (state `failed`) |

`lyrics` on a track job is `synced`, `plain`, `exists`, `instrumental`, `none`, `error` or
`null`; on an album job a count per result.

### Lyrics

| Method & path | |
|---|---|
| `POST /lyrics/fetch/{song_id}` | Navidrome song id → `{status: "found"\|"exists"\|"not_found"\|"instrumental"\|"error", synced, lines}`. Concurrent calls for a song are deduplicated; "not found" is cached for `on_demand_negative_cache_days` |
| `POST /lyrics/backfill?limit=` | Start a backfill run now |
| `GET /lyrics/status` | Settings summary, current and last run |


### Mixes and waveforms

| Method & path | |
|---|---|
| `GET /mixes?user=` | `{generated_at, user, mixes: [{key, title, subtitle, track_ids, family?, missing?}], excluded: {albums, artists, tracks}, kids, stats}`. `kids` is a **deprecated** alias of `excluded` |
| `POST /mixes/rebuild` | Rebuild all users now |
| `GET /wave/{song_id}` | Array of `bars` integers 0–100 |

Mix keys: `daily_1`…`daily_N`, `discover_weekly`, `release_radar`, `on_repeat`, `rediscover`,
`decade_1980`, `decade_1990`, `decade_2000`, `dance`, `most_played`.

### Playlists

Ids are provider-prefixed: `spotify:<22 chars>`, `deezer:<digits>`, `lastfm:geo:<ISO>`.

| Method & path | |
|---|---|
| `GET /playlists?country=XX&group=` | `[{id, provider, group, group_title, name, cover, count, followed, auto_download}]`. Groups: `added`, `charts`, then the catalog groups (default `genres`, `decades`, `moods`). `group=` returns one group only |
| `POST /playlists` | `{url}` (Spotify/Deezer URL or `provider:id`) → `{id, name}`, stored in `added` |
| `DELETE /playlists/{id}` | Remove a playlist from `added` |
| `GET /playlists/{id}` | `{id, provider, name, cover, tracks: [{title, artist, artists, duration, song_id, deezer_id?}], in_library, followed, auto_download}` |
| `POST /playlists/{id}/download` | Queue the missing tracks; returns the bulk state |
| `GET /playlists/{id}/download` | `{running, total, done, queued, not_found, active, progress, tracks: [{index, state, progress}], downloaded, failed}` |
| `POST /playlists/{id}/follow` | `{auto_download: bool}` → follow entry |
| `DELETE /playlists/{id}/follow` | Unfollow |
| `GET /follows` | `[{id, provider, name, cover, auto_download, followed_at, last_sync, last_new_tracks, in_library, count}]` |
| `POST /follows/sync` | Sync followed playlists now |

Charts for country `XX`: Spotify Top 50 `XX` (19 countries), Deezer "Top <country>" (68
countries, from the *Deezer Charts* account), Last.fm `geo.getTopTracks` (with an API key);
plus, if `include_global_charts`, Spotify Top 50 Global, Today's Top Hits and Deezer Top
Worldwide. Unknown country → global charts only. Followed playlists are refreshed daily at
`follow_sync_hour` (cache bypassed); `last_new_tracks` counts tracks not seen before and, with
`auto_download`, the missing tracks are queued with the same limits as a bulk download.
Writing the result into a Navidrome playlist is left to the client (with the user's own
Subsonic credentials).

Deprecated aliases for older app builds: `GET/POST /spotify`, `GET /spotify/{id}`,
`GET/POST /spotify/{id}/download` (bare Spotify ids, `group` = group title).

## License

GPL-3.0, see [LICENSE](LICENSE).
