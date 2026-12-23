"""Configuration.

Only bootstrap values come from the environment:
    UNDERTOW_TOKEN   API token (legacy fallback: DRIFT_TOKEN)
    UNDERTOW_DATA    data directory (default /data, legacy fallback: DATA_DIR)
    UNDERTOW_PORT    HTTP port (default 8095)

Everything else lives in <data>/config.json, validated by the pydantic models below and
editable from the /settings page. `get()` re-reads the file when it changes on disk, so
settings apply without a restart (the few that do not are marked `restart: true`).

On first run (no config.json yet) the file is seeded from the legacy environment variables
of the old single-file service, so an existing deployment keeps working unchanged.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import uuid
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .refs import parse_ref

log = logging.getLogger("undertow.config")


def _env(*names: str, default: str | None = None) -> str | None:
    for n in names:
        v = os.environ.get(n)
        if v not in (None, ""):
            return v
    return default


DATA = Path(_env("UNDERTOW_DATA", "DATA_DIR", default="/data"))
TOKEN = _env("UNDERTOW_TOKEN", "DRIFT_TOKEN", default="") or ""
PORT = int(_env("UNDERTOW_PORT", default="8095"))
CONFIG_FILE = DATA / "config.json"
BACKUP_FILE = DATA / "config.json.bak"
INVALID_FILE = DATA / "config.json.invalid"

MASK = "••••"


def F(default: Any = ..., description: str = "", *, title: str | None = None, secret: bool = False,
      restart: bool = False, advanced: bool = False, unit: str | None = None, widget: str | None = None,
      placeholder: str | None = None, default_factory: Callable | None = None, **kw) -> Any:
    """Field with UI metadata for the settings page: `title` is the label, `description` the help text,
    `unit` is shown next to numbers, `widget` picks a control (hour, country, tags, users, order, path,
    percent, template, lines), `placeholder` is an example value."""
    extra: dict[str, Any] = {}
    if advanced:
        extra["advanced"] = True
    if secret:
        extra["secret"] = True
    if restart:
        extra["restart"] = True
    if unit:
        extra["unit"] = unit
    if widget:
        extra["widget"] = widget
    if placeholder:
        extra["placeholder"] = placeholder
    if title is not None:
        kw["title"] = title
    if default_factory is not None:
        return Field(default_factory=default_factory, description=description, json_schema_extra=extra or None, **kw)
    return Field(default, description=description, json_schema_extra=extra or None, **kw)


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=False)


# ------------------------------------------------------------------ sections

class ServerSettings(_M):
    """HTTP server. The API token is set with the UNDERTOW_TOKEN environment variable and cannot be changed here."""
    cors_origins: list[str] = F(default_factory=list, title="Allowed browser origins", widget="tags",
                                placeholder="https://drift.example.com",
                                description="Web pages allowed to call this server from a browser. Use * for any. Leave empty unless a web app needs it.")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = F("INFO", "How much detail goes into the container log. DEBUG is useful when something misbehaves.", title="Log detail")


class PathMap(_M):
    navidrome_path: str = F(..., "The folder as Navidrome sees it, e.g. its library root.", title="Path in Navidrome", widget="path", placeholder="/music")
    local_path: str = F(..., "The same folder as mounted in the Undertow container.", title="Path here", widget="path", placeholder="/music")


class LibrarySettings(_M):
    """Your Navidrome library: where its database is and where the music files are mounted."""
    navidrome_db: str = F("/navidrome/navidrome.db", "Navidrome's database file, as mounted in this container. Read-only access is enough.",
                          title="Navidrome database", widget="path", placeholder="/navidrome/navidrome.db")
    navidrome_url: str = F("", "Address of your Navidrome server. Only used for links; nothing breaks without it.",
                           title="Navidrome address", placeholder="http://navidrome:4533")
    default_user: str = F("", "Whose mixes the app gets when it does not say. Leave empty to use the first mixes user, or Navidrome's first admin.",
                          title="Default Navidrome user", widget="user")
    music_dir: str = F("/music", "Where your music library is mounted in this container. New single tracks are saved inside it.",
                       title="Music folder", widget="path", placeholder="/music")
    path_mapping: list[PathMap] = F(default_factory=list, title="Path mappings", description=(
        "Only needed when Navidrome and Undertow see the music under different folders. "
        "If the connection test says files are not found, add a mapping from Navidrome's folder to this container's folder."))
    singles_subdir: str = F("Singles", "Subfolder of the music folder where single tracks are saved.", title="Singles folder", placeholder="Singles")
    singles_template: str = F("{album_artist}/{artist} - {title}", (
        "How single tracks are named, without the extension. Available fields: {artist} {title} {album} "
        "{album_artist} {year} {track}. A / makes a subfolder."), title="File name pattern", widget="template")
    match_cache_ttl: int = F(60, "How long the list of library tracks used for playlist matching is kept. New downloads show up in playlists after this.",
                             title="Library index refresh", unit="seconds", ge=0, le=86400)

    @field_validator("singles_template")
    @classmethod
    def _tpl(cls, v: str) -> str:
        try:
            v.format(artist="a", title="t", album="b", album_artist="aa", year="2000", track="1")
        except (KeyError, IndexError, ValueError) as e:
            raise ValueError(f"invalid template field: {e}") from None
        if not v.strip(" /"):
            raise ValueError("template is empty")
        return v


class MetadataSettings(_M):
    """Track and album metadata (search, download requests, release radar)."""
    deezer_enabled: bool = F(True, "Search the Deezer catalog from the app (metadata only, nothing is downloaded from Deezer). Search and download requests need it.",
                             title="Search the Deezer catalog")
    timeout: int = F(15, "How long to wait for Deezer before giving up.", title="Request timeout", unit="seconds", ge=1, le=120)


class YouTubeSettings(_M):
    """YouTube Music via yt-dlp: fast, lossy (usually Opus ~128-160 kbps)."""
    enabled: bool = F(False, "Download single tracks from YouTube Music. Fast, but lossy quality.", title="Download from YouTube Music")
    format: str = F("bestaudio[acodec=opus]/bestaudio", "yt-dlp format selector. The default picks the best audio stream.",
                    title="yt-dlp format", placeholder="bestaudio[acodec=opus]/bestaudio")
    codec: Literal["best", "opus", "m4a", "mp3", "flac", "vorbis"] = F("best", "File type after download. “Original stream” keeps the file as YouTube sends it, without re-encoding.", title="Audio format")
    cookies_file: str = F("", "Optional cookies.txt exported from a browser, for age-restricted tracks. Path inside the container.",
                          title="Cookies file", widget="path", placeholder="/data/cookies.txt")
    duration_tolerance: int = F(8, "Skip a result whose length differs from the real track by more than this.",
                                title="Length tolerance", unit="seconds", ge=1, le=60)
    auto_update: bool = F(True, "Update yt-dlp when the server starts and every night. YouTube changes often break older versions.",
                          title="Keep yt-dlp up to date", restart=True)


class SlskdSettings(_M):
    """Soulseek via slskd: lossless or high-bitrate files, slower."""
    enabled: bool = F(False, "Look for tracks on Soulseek through your slskd server.", title="Download from Soulseek")
    url: str = F("", "Address of your slskd server, as reachable from this container.", title="slskd address", placeholder="http://slskd:5030")
    api_key: str = F("", "Found in slskd's settings (web → authentication → api_keys).", title="slskd API key", secret=True)
    downloads_dir: str = F("/downloads", "slskd's download folder, as mounted in this container.", title="slskd downloads folder",
                           widget="path", placeholder="/downloads")
    formats: list[str] = F(default_factory=lambda: ["flac", "mp3"], title="Preferred file formats", widget="order",
                           description="Formats to accept, best first. Files in other formats are ignored.")
    min_bitrate: int = F(320, "Lossy files (like MP3) below this quality are skipped.", title="Minimum quality for lossy files", unit="kbps", ge=0, le=2000)
    search_timeout: int = F(25, "How long each Soulseek search collects results.", title="Search time", unit="seconds", ge=5, le=120)
    transfer_timeout: int = F(15, "Give up on a download that has not finished after this long.", title="Give up a download after", unit="minutes", ge=1, le=240)
    duration_tolerance: int = F(4, "Skip a file whose length differs from the real track by more than this. Files without a length are skipped.",
                                title="Length tolerance", unit="seconds", ge=1, le=60)
    upgrade_after_youtube: bool = F(True, "After a YouTube download, keep looking on Soulseek for a better file and replace it.",
                                    title="Upgrade YouTube downloads to better files")
    max_concurrent: int = F(2, "How many Soulseek searches and transfers run at the same time. The others wait their turn.",
                            title="Simultaneous Soulseek searches", unit="tracks", ge=1, le=10)

    @field_validator("formats")
    @classmethod
    def _fmts(cls, v: list[str]) -> list[str]:
        v = [x.strip().lower().lstrip(".") for x in v if x.strip()]
        if not v:
            raise ValueError("at least one format")
        return list(dict.fromkeys(v))


class LidarrPathMap(_M):
    lidarr_path: str = F(..., "The folder as Lidarr sees it.", title="Path in Lidarr", widget="path", placeholder="/music")
    local_path: str = F(..., "The same folder as mounted in the Undertow container.", title="Path here", widget="path", placeholder="/music")


class LidarrSettings(_M):
    """Lidarr for whole albums (MusicBrainz lookup, then Lidarr's own indexers and download clients)."""
    enabled: bool = F(False, "Send whole-album requests to Lidarr, which uses its own indexers and download clients.", title="Download albums with Lidarr")
    url: str = F("", "Address of your Lidarr server, as reachable from this container.", title="Lidarr address", placeholder="http://lidarr:8686")
    api_key: str = F("", "Found in Lidarr under Settings → General → Security.", title="Lidarr API key", secret=True)
    root_folder: str = F("", "Where Lidarr puts new artists. Leave empty to use Lidarr's first root folder.",
                         title="Root folder for new artists", widget="path", placeholder="/music")
    quality_profile_id: int = F(0, "Lidarr quality profile number for new artists. 0 = copy it from an existing artist.", title="Quality profile", unit="id", ge=0)
    metadata_profile_id: int = F(0, "Lidarr metadata profile number for new artists. 0 = copy it from an existing artist.", title="Metadata profile", unit="id", ge=0)
    path_mapping: list[LidarrPathMap] = F(default_factory=list, title="Path mappings",
                                          description="Only needed when Lidarr and Undertow see the music under different folders. Used to save lyrics next to album tracks.")
    give_up_hours: int = F(12, "Mark an album request as failed if Lidarr has not imported it by then.", title="Give up an album after", unit="hours", ge=1, le=720)


class DownloadSettings(_M):
    """Download sources. All are opt-in: enable only services you run and music you have the right to download."""
    max_concurrent_tracks: int = F(3, "How many tracks download at the same time when you download a whole playlist.",
                                   title="Simultaneous downloads", unit="tracks", ge=1, le=20)
    youtube: YouTubeSettings = F(default_factory=YouTubeSettings, description="YouTube Music (yt-dlp)", title="YouTube Music")
    slskd: SlskdSettings = F(default_factory=SlskdSettings, description="Soulseek (slskd)", title="Soulseek")
    lidarr: LidarrSettings = F(default_factory=LidarrSettings, description="Lidarr (albums)", title="Lidarr")


class LyricsSettings(_M):
    """Synced lyrics from LRCLIB, written as a `.lrc` file next to the audio file (Navidrome picks them up without a rescan)."""
    enabled: bool = F(True, "Look up synced lyrics after every download and save them next to the audio file.", title="Fetch lyrics for new downloads")
    providers: list[Literal["lrclib"]] = F(default_factory=lambda: ["lrclib"], description="Where lyrics come from, in order. LRCLIB is the only one for now.",
                                           title="Lyrics sources", widget="tags")
    lrclib_url: str = F("https://lrclib.net", "Change only if you run your own LRCLIB mirror.", title="LRCLIB address", placeholder="https://lrclib.net")
    write_plain_txt: bool = F(False, "When no synced lyrics exist, save the plain text as a .txt file instead.", title="Save plain lyrics too")
    duration_tolerance: int = F(8, "Ignore lyrics whose track length differs by more than this.", title="Length tolerance", unit="seconds", ge=1, le=60)
    pause_seconds: float = F(0.7, "Wait between requests to LRCLIB, to be polite to the service.", title="Pause between lookups", unit="seconds", ge=0, le=30)
    backfill_enabled: bool = F(False, "Every night, look for lyrics for library tracks that have none.", title="Fill in missing lyrics every night")
    backfill_hour: int = F(3, "When the nightly lyrics run starts (server time).", title="Start time", widget="hour", ge=0, le=23)
    backfill_limit: int = F(500, "How many tracks each nightly run checks.", title="Tracks per night", unit="tracks", ge=1, le=100000)
    retry_after_days: int = F(30, "Don't ask again for a track LRCLIB had nothing for until this much time has passed.",
                              title="Retry tracks without lyrics after", unit="days", ge=0, le=3650)
    on_demand: bool = F(True, "Let the app ask for lyrics of any track while it plays.", title="Lyrics on demand from the app")
    on_demand_negative_cache_days: float = F(7, "When a track has no lyrics, remember that for this long before asking again.",
                                             title="Remember “no lyrics” for", unit="days", ge=0, le=365)


class WaveformSettings(_M):
    """Waveforms shown by the player, computed with ffmpeg from the library files."""
    enabled: bool = F(True, "Draw the shape of each track in the player's seek bar.", title="Waveforms in the player")
    bars: int = F(100, "Detail of each waveform. Already computed tracks keep their old value.", title="Bars per track", unit="bars", ge=10, le=1000)
    max_concurrent: int = F(2, "How many tracks are analysed at the same time.", title="Simultaneous analyses", unit="tracks", ge=1, le=16)
    cache_dir: str = F("", "Where computed waveforms are stored. Leave empty for the data folder.", title="Cache folder", widget="path", placeholder="/data/waves")


class FamilyDef(_M):
    name: str = F(..., "Name shown on the mix.", title="Mix name", placeholder="Rock & Alternative")
    keywords: list[str] = F(default_factory=list, title="Genres", widget="tags", placeholder="rock",
                            description="A track belongs here when one of its genres contains one of these words.")


class ExclusionSettings(_M):
    """Content exclusions: tracks matching these rules never appear in mixes or recommendations, and their albums/artists are reported to the app in `excluded`."""
    enabled: bool = F(False, "Keep the tracks matched below out of mixes and recommendations.", title="Apply these rules")
    users: list[str] = F(default_factory=list, title="Playlists of these users", widget="users",
                         description="Every track in any playlist owned by these Navidrome users is excluded.")
    playlists: list[str] = F(default_factory=list, title="Playlists with these names", widget="tags",
                             description="Tracks in playlists with exactly these names, from any user.")
    genres: list[str] = F(default_factory=list, title="Genres", widget="tags",
                          description="Tracks whose genre contains one of these words.")
    words: list[str] = F(default_factory=list, title="Words in artist or album", widget="tags",
                         description="Tracks whose artist or album name contains one of these words.")
    artist_share: float = F(0.2, "Exclude a whole artist once this share of their tracks is excluded.",
                            title="Exclude the whole artist from", widget="percent", unit="%", ge=0.01, le=1)


DEFAULT_FAMILIES = [
    ("Dance & Electronic", ["dance", "electro", "edm", "house", "techno", "trance", "electronic", "eurodance", "dubstep", "drum"]),
    ("Hip Hop & Rap", ["hip hop", "hip-hop", "rap", "trap", "drill"]),
    ("Latin", ["latin", "latina", "reggaeton", "salsa", "bachata", "urbano"]),
    ("Rock & Alternative", ["rock", "alternative", "indie", "punk", "metal", "grunge"]),
    ("R&B & Soul", ["r&b", "soul", "funk", "rnb"]),
    ("Singer-Songwriter & Acoustic", ["singer-songwriter", "cantautor", "folk", "acoustic"]),
    ("Pop", ["pop"]),
]


class MixesSettings(_M):
    """"Made for you" mixes built every night from Navidrome listening history and AudioMuse-AI similarity."""
    enabled: bool = F(True, "Build personal mixes every night from what you listen to.", title="Build mixes")
    users: list[str] = F(default_factory=list, title="Build mixes for", widget="users",
                         description="Navidrome users who get mixes. The first is the default. Leave empty for the default user only.")
    extra_users: list[str] = F(default_factory=list, title="Library playlists for", widget="users",
                               description="Users who also get the library playlists below (decades, Dance, Most Played).")
    rebuild_hour: int = F(5, "When the nightly rebuild runs (server time).", title="Rebuild time", widget="hour", ge=0, le=23)
    output_dir: str = F("", "Where the mix files are written. Leave empty for the data folder.", title="Output folder", widget="path", placeholder="/data")
    daily_mix_count: int = F(5, "One mix per genre family. 0 turns Daily Mixes off.", title="Daily Mixes", unit="mixes", ge=0, le=10)
    discover_weekly: bool = F(True, "Never-played tracks similar to your favourites. Changes every Monday.", title="Discover Weekly")
    release_radar: bool = F(True, "Recent additions from artists you listen to.", title="Release Radar")
    release_radar_missing: bool = F(True, "Also list recent albums by those artists that you don't have yet (from Deezer).", title="Include albums you don't have")
    on_repeat: bool = F(True, "What you played most in the last 30 days.", title="On Repeat")
    rediscover: bool = F(True, "Tracks you loved but haven't heard for 60 days.", title="Rediscover")
    decades: bool = F(True, "80s, 90s and 2000s playlists from your library.", title="Decades")
    dance: bool = F(True, "A Dance playlist from your library.", title="Dance")
    most_played: bool = F(True, "Your most played tracks of all time.", title="Most Played")
    audiomuse_url: str = F("", "Address of AudioMuse-AI. It finds tracks that sound alike; without it mixes use listening history only.",
                           title="AudioMuse-AI address", placeholder="http://audiomuse:8000")
    audiomuse_token: str = F("", "Only if your AudioMuse-AI asks for one.", title="AudioMuse-AI token", secret=True)
    exclusions: ExclusionSettings = F(default_factory=ExclusionSettings, description="Content exclusions", title="Exclude content from mixes", advanced=True)
    seasonal_words: list[str] = F(default_factory=lambda: ["christmas", "xmas", "holiday", "jingle", "natale", "navidad", "noël", "noel", "weihnacht"],
                                  title="Seasonal words", widget="tags",
                                  description="Tracks with these words are treated as seasonal and kept out of the library playlists.")
    families: list[FamilyDef] = F(default_factory=lambda: [FamilyDef(name=n, keywords=k) for n, k in DEFAULT_FAMILIES],
                                  title="Genre families",
                                  description="Each Daily Mix covers one family. A track goes to the first family that matches. The family with “dance” also feeds the Dance playlist.")


class NativePlaylistSettings(_M):
    """Mixes written as native Navidrome playlists by the `nd_playlists.py` command (run on the host with write access to the database)."""
    users: list[str] = F(default_factory=list, title="Users", widget="users",
                         description="Whose mixes are copied into Navidrome when the command runs without names.")
    prefix: str = F("Drift · ", "Start of the playlist names. Only playlists starting with this are ever changed or removed.",
                    title="Playlist name prefix", placeholder="Drift · ", min_length=1)
    navidrome_db_rw: str = F("", "Path of Navidrome's database with write access, on the machine running the command. Leave empty to use the database path above.",
                             title="Writable database path", widget="path", placeholder="/srv/navidrome/data/navidrome.db")


class PlaylistProviders(_M):
    spotify: bool = F(True, "Spotify editorial playlists (public page, up to 100 tracks each).", title="Spotify")
    deezer: bool = F(True, "Deezer playlists and country charts.", title="Deezer")
    lastfm: bool = F(False, "Last.fm country charts. Needs a free Last.fm API key.", title="Last.fm")


class PlaylistGroup(_M):
    key: str = F(..., "Stable id (lowercase letters, digits, _ or -). `added` holds playlists added from the app.",
                 title="Group id", pattern=r"^[a-z0-9_-]{1,40}$")
    title: str = F(..., "Title shown in the app.", title="Title")
    playlists: list[str] = F(default_factory=list, title="Playlists",
                             description="Playlist references: spotify:<id>, deezer:<id>, lastfm:geo:<ISO>, or a pasted URL.")

    @field_validator("playlists")
    @classmethod
    def _refs(cls, v: list[str]) -> list[str]:
        out = []
        for s in v:
            if s.strip():
                out.append(parse_ref(s))
        return list(dict.fromkeys(out))


SP = "spotify:"
DEFAULT_CATALOG = [
    ("genres", "Genres", ["37i9dQZF1DX0XUsuxWHRQd", "37i9dQZF1DWXRqgorJj26U", "37i9dQZF1DX10zKzsJ2jva",
                          "37i9dQZF1DWY7IeIP1cdjF", "37i9dQZF1DX4dyzvuaRJ0n", "37i9dQZF1DX76Wlfdnj7AP"]),
    ("decades", "Decades", ["37i9dQZF1DX4UtSsGT1Sbe", "37i9dQZF1DXbTxeAdrVG2l", "37i9dQZF1DX4o1oenSJRJd"]),
    ("moods", "Moods", ["37i9dQZF1DX4WYpdgoIcn6", "37i9dQZF1DX3rxVfibe1L0", "37i9dQZF1DWWMOmoXKqHTD",
                        "37i9dQZF1DWZeKCadgRdKQ", "37i9dQZF1DX4sWSpwq3LiO", "37i9dQZF1DWWQRwui0ExPn"]),
]


def _default_catalog() -> list[PlaylistGroup]:
    return [PlaylistGroup(key="added", title="Added by you", playlists=[])] + [
        PlaylistGroup(key=k, title=t, playlists=[SP + p for p in ps]) for k, t, ps in DEFAULT_CATALOG]


class PlaylistSettings(_M):
    """Editorial playlists and charts, matched against your library. The `charts` group is built automatically."""
    providers: PlaylistProviders = F(default_factory=PlaylistProviders, description="Providers", title="Playlist sources")
    chart_country: str = F("auto", "Which country's charts to show. Automatic uses the country of the phone.",
                           title="Charts country", widget="country")
    include_global_charts: bool = F(True, "Also show Spotify Top 50 Global, Today's Top Hits and Deezer Top Worldwide.", title="Include global charts")
    cache_ttl_hours: float = F(6, "How long playlist contents are kept before they are read again.", title="Refresh playlists every", unit="hours", ge=0, le=168)
    max_tracks: int = F(200, "Longest Deezer or Last.fm playlist that is read in full.", title="Tracks per playlist", unit="tracks", ge=10, le=2000)
    catalog: list[PlaylistGroup] = F(default_factory=_default_catalog, title="Playlist groups",
                                     description="Groups of playlists shown in the app, in this order.")
    follow_sync_enabled: bool = F(True, "Every day, refresh the playlists you follow in the app and download new tracks of those with auto-download on.",
                                  title="Keep followed playlists up to date")
    follow_sync_hour: int = F(4, "When the daily refresh runs (server time). Keep it before the mixes rebuild.",
                              title="Refresh time", widget="hour", ge=0, le=23)

    @field_validator("chart_country")
    @classmethod
    def _country(cls, v: str) -> str:
        v = v.strip()
        if v.lower() == "auto":
            return "auto"
        if len(v) != 2 or not v.isalpha():
            raise ValueError("use `auto` or a two-letter ISO country code")
        return v.upper()

    @field_validator("catalog")
    @classmethod
    def _groups(cls, v: list[PlaylistGroup]) -> list[PlaylistGroup]:
        keys = [g.key for g in v]
        if "charts" in keys:
            raise ValueError("`charts` is reserved: that group is built automatically")
        dup = {k for k in keys if keys.count(k) > 1}
        if dup:
            raise ValueError(f"duplicate group key: {', '.join(sorted(dup))}")
        return v


class LastfmSettings(_M):
    """Last.fm (optional). Scrobbling is not done here: configure it in Navidrome."""
    api_key: str = F("", "Free key from last.fm/api/account/create. Only used for country charts.", title="Last.fm API key", secret=True)


class Settings(_M):
    server: ServerSettings = F(default_factory=ServerSettings, description="Server", title="Server")
    library: LibrarySettings = F(default_factory=LibrarySettings, description="Library", title="Library")
    metadata: MetadataSettings = F(default_factory=MetadataSettings, description="Metadata", title="Search")
    downloads: DownloadSettings = F(default_factory=DownloadSettings, description="Downloads", title="Downloads")
    lyrics: LyricsSettings = F(default_factory=LyricsSettings, description="Lyrics", title="Lyrics")
    waveforms: WaveformSettings = F(default_factory=WaveformSettings, description="Waveforms", title="Waveforms")
    mixes: MixesSettings = F(default_factory=MixesSettings, description="Mixes", title="Mixes")
    native_playlists: NativePlaylistSettings = F(default_factory=NativePlaylistSettings, description="Native Navidrome playlists", title="Mixes as Navidrome playlists")
    playlists: PlaylistSettings = F(default_factory=PlaylistSettings, description="Playlists & charts", title="Charts & playlists")
    lastfm: LastfmSettings = F(default_factory=LastfmSettings, description="Last.fm", title="Last.fm")


# ------------------------------------------------------------------ secrets

def _secret_paths(model: type[BaseModel], prefix: tuple = ()) -> list[tuple]:
    out = []
    for name, f in model.model_fields.items():
        extra = f.json_schema_extra if isinstance(f.json_schema_extra, dict) else {}
        ann = f.annotation
        if extra.get("secret"):
            out.append(prefix + (name,))
        elif isinstance(ann, type) and issubclass(ann, BaseModel):
            out += _secret_paths(ann, prefix + (name,))
    return out


SECRET_PATHS = _secret_paths(Settings)


def _dig(d: dict, path: tuple):
    for k in path[:-1]:
        d = d.setdefault(k, {}) if isinstance(d, dict) else {}
    return d


def mask_value(v: str) -> str:
    if not v:
        return ""
    return MASK + (v[-4:] if len(v) >= 12 else "")


def masked_dump(s: Settings) -> dict:
    d = s.model_dump(mode="json")
    for p in SECRET_PATHS:
        parent = _dig(d, p)
        parent[p[-1]] = mask_value(parent.get(p[-1], ""))
    return d


def unmask(new: dict, old: Settings) -> dict:
    """A masked value sent back by the settings page means 'unchanged'."""
    od = old.model_dump(mode="json")
    for p in SECRET_PATHS:
        parent = _dig(new, p)
        v = parent.get(p[-1])
        if isinstance(v, str) and v.startswith(MASK):
            parent[p[-1]] = _dig(od, p).get(p[-1], "")
        elif isinstance(v, dict) and v.get("set"):
            parent[p[-1]] = _dig(od, p).get(p[-1], "")
    return new


# ------------------------------------------------------------------ load / save

_lock = threading.RLock()
_cache: tuple[int, Settings] | None = None
_unread = False     # config.json on disk could not be read: what it says is not in memory
_hooks: list[Callable[[Settings], None]] = []


def on_change(fn: Callable[[Settings], None]):
    _hooks.append(fn)
    return fn


def _run_hooks(s: Settings):
    for h in _hooks:
        try:
            h(s)
        except Exception:  # noqa: BLE001
            log.exception("settings hook %s", getattr(h, "__name__", h))


def _mtime() -> int:
    try:
        return CONFIG_FILE.stat().st_mtime_ns
    except FileNotFoundError:
        return -1


_override: ContextVar[Settings | None] = ContextVar("undertow_settings_override", default=None)


def override(s: Settings):
    """Use `s` instead of the saved settings in the current context (connection tests of unsaved drafts)."""
    return _override.set(s)


def override_reset(token) -> None:
    _override.reset(token)


def get() -> Settings:
    """Current settings; re-read when config.json changes on disk."""
    global _cache, _unread
    o = _override.get()
    if o is not None:
        return o
    m = _mtime()
    c = _cache
    if c is not None and c[0] == m:
        return c[1]
    with _lock:
        m = _mtime()
        if _cache is not None and _cache[0] == m:
            return _cache[1]
        if m == -1:
            s = migrate_from_env()
            save(s)
            return s
        try:
            s = Settings.model_validate_json(CONFIG_FILE.read_text(encoding="utf-8"))
            _unread = False
        except (ValidationError, ValueError, OSError) as e:
            log.error("config.json is invalid, keeping the previous settings: %s", e)
            s = _cache[1] if _cache else Settings()
            _unread = True
        _cache = (m, s)
    _run_hooks(s)
    return s


def save(s: Settings) -> Settings:
    """Atomic write (tmp + replace), keeping the previous file as config.json.bak. A file that could not
    be read is set aside as config.json.invalid: it may hold the only copy of the API keys."""
    global _cache, _unread
    with _lock:
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = DATA / f"config.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(s.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)   # holds API keys
        except OSError:
            pass
        if _unread and CONFIG_FILE.exists():
            CONFIG_FILE.replace(INVALID_FILE)
            log.warning("the invalid config.json was kept as %s", INVALID_FILE)
        elif CONFIG_FILE.exists():
            try:
                shutil.copy2(CONFIG_FILE, BACKUP_FILE)
            except OSError:
                log.warning("could not write %s", BACKUP_FILE)
        tmp.replace(CONFIG_FILE)
        _unread = False
        _cache = (_mtime(), s)
    _run_hooks(s)
    return s


# ------------------------------------------------------------------ first-run migration

LEGACY_KEYS = ("DRIFT_TOKEN", "MUSIC_DIR", "SINGLES_SUBDIR", "SLSKD_URL", "SLSKD_API_KEY", "SLSKD_DOWNLOADS",
               "SLSKD_UPGRADE", "LIDARR_URL", "LIDARR_API_KEY", "NAVIDROME_DB", "NAVIDROME_DB_RW", "NAVIDROME_USER",
               "NAVIDROME_KIDS_USER", "NAVIDROME_KIDS_PLAYLISTS", "AUDIOMUSE_URL", "AUDIOMUSE_API_TOKEN",
               "MIXES_USERS", "MIXES_EXTRA_USERS", "MIXES_FILE", "DATA_DIR")


def _split(v: str | None, sep: str = ",") -> list[str]:
    return [x.strip() for x in (v or "").split(sep) if x.strip()]


def migrate_from_env() -> Settings:
    """Seed a fresh config. On a legacy deployment (old env vars present) reproduce its behaviour."""
    s = Settings()
    e = os.environ.get
    legacy = [k for k in LEGACY_KEYS if e(k)]
    if legacy:
        log.info("first run: importing settings from legacy environment variables: %s", ", ".join(legacy))
        lib = s.library
        lib.navidrome_db = e("NAVIDROME_DB") or lib.navidrome_db
        lib.music_dir = e("MUSIC_DIR") or lib.music_dir
        # the old service always wrote singles to this folder: keep it so existing files are found
        lib.singles_subdir = e("SINGLES_SUBDIR") or "Singoli"
        lib.default_user = e("NAVIDROME_USER") or ""

        # the old service always used YouTube first
        s.downloads.youtube.enabled = True
        sl = s.downloads.slskd
        if e("SLSKD_API_KEY"):
            sl.enabled = True
            sl.api_key = e("SLSKD_API_KEY") or ""
            sl.url = (e("SLSKD_URL") or "http://gluetun-slskd:5030").rstrip("/")
        sl.downloads_dir = e("SLSKD_DOWNLOADS") or sl.downloads_dir
        sl.upgrade_after_youtube = (e("SLSKD_UPGRADE") or "1") == "1"
        if e("LIDARR_API_KEY"):
            ld = s.downloads.lidarr
            ld.enabled = True
            ld.api_key = e("LIDARR_API_KEY") or ""
            ld.url = (e("LIDARR_URL") or "http://gluetun:8686").rstrip("/")

        mx = s.mixes
        mx.users = _split(e("MIXES_USERS")) or ([e("NAVIDROME_USER")] if e("NAVIDROME_USER") else [])
        mx.extra_users = _split(e("MIXES_EXTRA_USERS"))
        mx.audiomuse_url = (e("AUDIOMUSE_URL") or "").rstrip("/")
        mx.audiomuse_token = e("AUDIOMUSE_API_TOKEN") or ""
        if mx.audiomuse_token and not mx.audiomuse_url:
            log.warning("AUDIOMUSE_API_TOKEN is set but AUDIOMUSE_URL is not: set the AudioMuse URL in /settings")
        if e("MIXES_FILE"):
            mx.output_dir = os.path.dirname(e("MIXES_FILE") or "")
        # the old service always applied its exclusion filter: map the legacy variables onto the rules
        k = mx.exclusions
        k.users = _split(e("NAVIDROME_KIDS_USER"), ",")
        k.playlists = _split(e("NAVIDROME_KIDS_PLAYLISTS"), "|")
        k.genres = _split(e("NAVIDROME_KIDS_GENRES"), "|")
        k.words = _split(e("NAVIDROME_KIDS_WORDS"), "|")
        k.enabled = bool(k.users or k.playlists or k.genres or k.words)
        if e("MIXES_SEASONAL_WORDS"):
            mx.seasonal_words = _split(e("MIXES_SEASONAL_WORDS"), "|")
        s.native_playlists.navidrome_db_rw = e("NAVIDROME_DB_RW") or ""
        s.native_playlists.users = _split(e("NATIVE_PLAYLISTS_USERS"))

    extra = DATA / "spotify_extra.json"
    if extra.exists():
        try:
            ids = [parse_ref(x) for x in json.loads(extra.read_text()) if isinstance(x, str)]
            added = next(g for g in s.playlists.catalog if g.key == "added")
            added.playlists = list(dict.fromkeys(ids + added.playlists))
            log.info("first run: imported %d playlists from spotify_extra.json", len(ids))
        except (ValueError, OSError, StopIteration) as x:
            log.warning("spotify_extra.json not imported: %s", x)
    return Settings.model_validate(s.model_dump())


def data_path(sub: str) -> Path:
    return DATA / sub
