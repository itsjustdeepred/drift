import asyncio

import httpx
import pytest
from fastapi import HTTPException

from undertow.playlists import catalog


def test_short_link_detection():
    assert catalog.is_short_link("https://link.deezer.com/s/abc")
    assert catalog.is_short_link("https://DEEZER.page.link/abc")
    assert not catalog.is_short_link("http://link.deezer.com/s/abc")
    assert not catalog.is_short_link("https://internal.example/?x=link.deezer.com")
    assert not catalog.is_short_link("https://link.deezer.com.evil.example/s/abc")
    assert not catalog.is_short_link("https://user@link.deezer.com/s/abc")
    assert not catalog.is_short_link("https://link.deezer.com:8443/s/abc")
    assert not catalog.is_short_link("deezer:123")
    assert not catalog.is_short_link("")


def test_deezer_host():
    assert catalog.is_deezer_url("https://www.deezer.com/en/playlist/1")
    assert catalog.is_deezer_url("https://deezer.com/playlist/1")
    assert not catalog.is_deezer_url("https://notdeezer.com/playlist/1")
    assert not catalog.is_deezer_url("https://deezer.com.evil.example/playlist/1")
    assert not catalog.is_deezer_url("http://www.deezer.com/playlist/1")


def _client_factory(monkeypatch, routes, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        loc = routes.get(str(request.url))
        return httpx.Response(302, headers={"location": loc}) if loc else httpx.Response(200)
    real = httpx.AsyncClient
    monkeypatch.setattr(catalog.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_resolve_follows_short_link(monkeypatch):
    seen = []
    _client_factory(monkeypatch, {"https://link.deezer.com/s/abc": "https://www.deezer.com/en/playlist/123?utm=x"}, seen)
    assert asyncio.run(catalog.resolve_input("https://link.deezer.com/s/abc")) == "deezer:123"
    assert seen == ["https://link.deezer.com/s/abc"]      # the playlist page itself is not fetched


def test_resolve_refuses_foreign_redirect(monkeypatch):
    seen = []
    _client_factory(monkeypatch, {"https://link.deezer.com/s/abc": "http://127.0.0.1:8080/admin"}, seen)
    with pytest.raises(HTTPException) as e:
        asyncio.run(catalog.resolve_input("https://link.deezer.com/s/abc"))
    assert e.value.status_code == 400
    assert seen == ["https://link.deezer.com/s/abc"]


def test_resolve_does_not_fetch_lookalikes(monkeypatch):
    seen = []
    _client_factory(monkeypatch, {}, seen)
    with pytest.raises(HTTPException):
        asyncio.run(catalog.resolve_input("http://internal.example/?link.deezer.com"))
    assert seen == []
    assert asyncio.run(catalog.resolve_input("https://www.deezer.com/playlist/42")) == "deezer:42"


def test_bulk_view_with_pruned_job():
    st = {"running": False, "total": 2, "done": 2, "queued": 1, "not_found": 1,
          "items": {0: "0123456789abcdef0123456789abcdef", 1: "not_found"}}
    v = catalog.view(st)
    assert [t["state"] for t in v["tracks"]] == ["done", "not_found"]
    assert v["progress"] == 100.0 and not v["active"] and "final" not in v


def test_deezer_error_on_a_later_page_is_not_a_shorter_playlist(monkeypatch):
    def handler(req: httpx.Request) -> httpx.Response:
        if not req.url.path.endswith("/tracks"):
            return httpx.Response(200, json={"title": "Mine"})
        if req.url.params["index"] == "0":
            return httpx.Response(200, json={"next": "x", "data": [
                {"id": i, "title": f"T{i}", "artist": {"name": "A"}} for i in range(100)]})
        return httpx.Response(200, json={"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}})

    real = httpx.AsyncClient
    monkeypatch.setattr(catalog.dzp.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(catalog, "_cache", {})
    with pytest.raises(HTTPException) as e:
        asyncio.run(catalog.fetch("deezer:42"))
    assert e.value.status_code == 502 and catalog._cache == {}
