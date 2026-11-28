"""Small persistent runtime state (last mixes build, last lyrics backfill...) in <data>/state.json."""
from __future__ import annotations

import json
import threading
import uuid

from . import config

_lock = threading.Lock()


def _file():
    return config.DATA / "state.json"


def load() -> dict:
    try:
        return json.loads(_file().read_text())
    except (OSError, ValueError):
        return {}


def put(key: str, value) -> None:
    with _lock:
        d = load()
        d[key] = value
        config.DATA.mkdir(parents=True, exist_ok=True)
        tmp = config.DATA / f"state.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
        tmp.replace(_file())
