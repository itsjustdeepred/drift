import urllib.error
from collections import Counter

import pytest

from undertow import mixes


class FakeLibrary:
    """30 played tracks, 30 never played, one artist each."""
    excluded = excluded_album_ids = excluded_artist_ids = starred = frozenset()

    def __init__(self, user):
        ids = [f"played{i}" for i in range(30)] + [f"new{i}" for i in range(30)]
        self.tracks = {m: {"artist": m, "artist_id": m, "album_id": m, "created_at": ""} for m in ids}
        self.scrobbles = [(m, mixes.time.time()) for m in ids[:30]]
        self.genres, self.pop = {}, Counter()

    def ok(self, m):
        return m in self.tracks


@pytest.fixture
def build(monkeypatch, tmp_path):
    s = mixes.config.get().model_copy(deep=True)
    s.mixes.audiomuse_url = "http://audiomuse"
    s.mixes.release_radar = False
    monkeypatch.setattr(mixes.config, "get", lambda: s)
    monkeypatch.setattr(mixes, "Library", FakeLibrary)
    monkeypatch.setattr(mixes, "out_path", lambda user: str(tmp_path / "mixes.json"))

    def run():
        return {m["key"]: m["track_ids"] for m in mixes.build("alice")["mixes"]}
    return run


def test_discover_weekly_survives_an_audiomuse_outage(monkeypatch, build):
    with monkeypatch.context() as m:
        m.setattr(mixes, "similar", lambda mid, n: [(f"new{i}", 0.1) for i in range(10)])
        before = build()["discover_weekly"]
    assert len(before) == 10

    asked = []

    def down(*a, **kw):
        asked.append(a)
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(mixes.urllib.request, "urlopen", down)
    assert build()["discover_weekly"] == before
    assert len(asked) == 3


def test_tracks_audiomuse_does_not_know_are_not_an_outage(monkeypatch, build):
    def urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, None)

    monkeypatch.setattr(mixes.urllib.request, "urlopen", urlopen)
    assert mixes.similar("x") == []
