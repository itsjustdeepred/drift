"""Waveforms: RMS bars (0-100) of a library track, computed with ffmpeg and cached as JSON."""
from __future__ import annotations

import subprocess
import threading
from array import array
from pathlib import Path

from . import config, library

_sem_lock = threading.Lock()
_sem: tuple[int, threading.Semaphore] | None = None


def _semaphore() -> threading.Semaphore:
    """ffmpeg on a long FLAC is heavy: limit how many run at once (changes apply live)."""
    global _sem
    n = config.get().waveforms.max_concurrent
    with _sem_lock:
        if _sem is None or _sem[0] != n:
            _sem = (n, threading.Semaphore(n))
        return _sem[1]


def cache_dir() -> Path:
    d = config.get().waveforms.cache_dir
    return Path(d) if d else config.DATA / "waves"


def compute(song_id: str) -> list[int] | None:
    path = library.song_path(song_id)
    if path is None or not path.is_file():
        return None
    bars = config.get().waveforms.bars
    with _semaphore():
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
                             capture_output=True, timeout=120).stdout
    a = array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if not a:
        return None
    step = max(1, len(a) // bars)
    rms = []
    for i in range(bars):
        chunk = a[i * step:(i + 1) * step] or array("h", [0])
        rms.append((sum(x * x for x in chunk[::4]) / max(1, len(chunk[::4]))) ** 0.5)
    top = max(rms) or 1
    return [round(100 * (r / top) ** 0.7) for r in rms]   # root curve: quiet passages stay visible
