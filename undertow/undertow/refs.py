"""Playlist references: provider-prefixed ids and the URLs users paste.

Canonical forms:
    spotify:<22 chars>        e.g. spotify:37i9dQZEVXbMDoHDwVN2tF
    deezer:<digits>           e.g. deezer:3155776842
    lastfm:geo:<ISO code>     e.g. lastfm:geo:NL
"""
from __future__ import annotations

import re

PROVIDERS = ("spotify", "deezer", "lastfm")

_SP_URL = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]{2}/)?(?:embed/)?playlist/|spotify:playlist:)([A-Za-z0-9]{22})")
_DZ_URL = re.compile(r"deezer\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?playlist/(\d+)")


def parse_ref(s: str) -> str:
    """Normalise a pasted URL / URI / prefixed id to `provider:id`. Raises ValueError."""
    s = (s or "").strip()
    m = _SP_URL.search(s)
    if m:
        return f"spotify:{m.group(1)}"
    m = _DZ_URL.search(s)
    if m:
        return f"deezer:{m.group(1)}"
    m = re.fullmatch(r"spotify:([A-Za-z0-9]{22})", s)
    if m:
        return s
    m = re.fullmatch(r"deezer:(\d{1,20})", s)
    if m:
        return s
    m = re.fullmatch(r"lastfm:geo:([A-Za-z]{2})", s)
    if m:
        return f"lastfm:geo:{m.group(1).upper()}"
    if re.fullmatch(r"[A-Za-z0-9]{22}", s):
        return f"spotify:{s}"
    if re.fullmatch(r"\d{1,20}", s):
        return f"deezer:{s}"
    raise ValueError(f"not a Spotify/Deezer playlist link or provider:id reference: {s[:80]!r}")


def split_ref(ref: str) -> tuple[str, str]:
    provider, _, rest = ref.partition(":")
    return provider, rest
