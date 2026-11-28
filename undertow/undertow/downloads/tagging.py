"""Cover download and tag writing for downloaded tracks."""
from __future__ import annotations

import base64
import logging
from pathlib import Path

import httpx

log = logging.getLogger("undertow.tags")


async def fetch_cover(url: str | None) -> bytes | None:
    if not url:
        return None
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get(url)
            return r.content if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


def tag(path: Path, meta: dict, cover: bytes | None):
    import mutagen
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC, ID3, TALB, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK, TSRC
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.oggopus import OggOpus
    from mutagen.oggvorbis import OggVorbis

    ext = path.suffix.lower()
    year = (meta.get("date") or "")[:10]
    if ext in (".opus", ".ogg", ".flac"):
        f = FLAC(path) if ext == ".flac" else OggOpus(path) if ext == ".opus" else OggVorbis(path)
        if f.tags is None:
            f.add_tags()
        f.tags.clear()
        f["title"], f["artist"], f["album"] = meta["title"], meta["artist"], meta["album"]
        f["albumartist"] = meta["album_artist"]
        if year: f["date"] = year
        if meta.get("track"): f["tracknumber"] = str(meta["track"])
        if meta.get("disc"): f["discnumber"] = str(meta["disc"])
        if meta.get("isrc"): f["isrc"] = meta["isrc"]
        if cover:
            pic = Picture(); pic.type = 3; pic.mime = "image/jpeg"; pic.data = cover
            if ext == ".flac":
                f.clear_pictures(); f.add_picture(pic)
            else:
                f["metadata_block_picture"] = base64.b64encode(pic.write()).decode()
        f.save()
    elif ext == ".m4a":
        f = MP4(path)
        f["\xa9nam"], f["\xa9ART"], f["\xa9alb"], f["aART"] = meta["title"], meta["artist"], meta["album"], meta["album_artist"]
        if year: f["\xa9day"] = year
        if meta.get("track"): f["trkn"] = [(int(meta["track"]), 0)]
        if cover: f["covr"] = [MP4Cover(cover, MP4Cover.FORMAT_JPEG)]
        f.save()
    elif ext == ".mp3":
        try:
            f = ID3(path)
        except mutagen.MutagenError:
            f = ID3()
        f.delall("APIC")
        f.add(TIT2(encoding=3, text=meta["title"])); f.add(TPE1(encoding=3, text=meta["artist"]))
        f.add(TALB(encoding=3, text=meta["album"])); f.add(TPE2(encoding=3, text=meta["album_artist"]))
        if year: f.add(TDRC(encoding=3, text=year))
        if meta.get("track"): f.add(TRCK(encoding=3, text=str(meta["track"])))
        if meta.get("disc"): f.add(TPOS(encoding=3, text=str(meta["disc"])))
        if meta.get("isrc"): f.add(TSRC(encoding=3, text=meta["isrc"]))
        if cover: f.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
        f.save(path)
    else:
        log.warning("tag: format %s not supported, file left untagged: %s", ext, path.name)
