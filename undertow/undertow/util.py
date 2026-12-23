"""Small string and path helpers shared by the matching and download code."""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import unicodedata
import uuid
from pathlib import Path

AUDIO_EXTS = ("flac", "mp3", "opus", "m4a", "ogg", "webm", "wav", "aiff", "alac", "ape", "wv")
LOSSLESS = ("flac", "wav", "aiff", "alac", "ape", "wv")
# words marking a different version of a song (live, remix, karaoke...)
BAD_WORDS = ("live", "remix", "cover", "karaoke", "sped up", "slowed", "instrumental", "acoustic")


def norm(s: str) -> str:
    """Lowercase matching key: accents folded, letters and digits of any script kept, the rest is a space."""
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = re.sub(r"\((feat|ft|with)[^)]*\)|\[[^\]]*\]", " ", s)
    # combining marks are dropped (not turned into a space) so that accented words stay whole
    s = "".join(ch if ch.isalnum() else " " for ch in s if not unicodedata.category(ch).startswith("M"))
    return " ".join(s.split())


def clean_title(t: str) -> str:
    """Normalised title without remaster/edit suffixes and featured artists (library matching key)."""
    t = re.sub(r"\s+-\s+(\d{4} )?(remaster(ed)?|radio edit|single version|mono|stereo).*$", "", t or "", flags=re.I)
    t = re.sub(r"\((feat|ft|with)\.?[^)]*\)", "", t, flags=re.I)
    return norm(t)


def safe(s: str) -> str:
    """A string usable as a single path component. File systems count bytes (255 at most, extension
    included), and a Japanese or Chinese character takes three."""
    s = re.sub(r'[\\/:*?"<>|]+', "_", s or "").strip(" .")[:120]
    return s.encode(errors="ignore")[:240].decode(errors="ignore") or "_"


def withext(stem: Path, ext: str) -> Path:
    """stem + extension. Not with_suffix(), which cuts titles containing a dot ("Mr. Brightside")."""
    return stem.parent / (stem.name + ext)


def place(src: Path, dst: Path) -> Path:
    """Move a finished file into the library. `src` is usually on another volume, so this is a copy that
    can be interrupted: until it is complete it has a name nobody takes for a track."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{uuid.uuid4().hex}.part")
    try:
        try:
            os.rename(src, tmp)
        except OSError:
            shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    with contextlib.suppress(OSError):      # already gone after a rename; a read-only source stays
        src.unlink()
    return dst


def existing_audio(stem: Path) -> Path | None:
    if not stem.parent.is_dir():
        return None
    for p in stem.parent.iterdir():
        rest = p.name[len(stem.name):]
        if p.name.startswith(stem.name) and rest[:1] == "." and rest[1:].lower() in AUDIO_EXTS:
            return p
    return None


def is_variant(want: str, have: str) -> bool:
    """True if `have` is a different version (live, remix, karaoke...) that `want` does not ask for."""
    h, w = f" {norm(have)} ", f" {norm(want)} "
    return any(f" {b} " in h and f" {b} " not in w for b in BAD_WORDS)


def tokens_match(want: str, have: str, ratio: float = 0.8) -> bool:
    w = set(norm(want).split())
    h = set(norm(have).split())
    return bool(w) and len(w & h) / len(w) >= ratio
