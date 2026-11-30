import asyncio
import json
import time

from undertow import main


def test_missing_mixes_are_built_once(monkeypatch, tmp_path):
    out = tmp_path / "mixes.json"
    builds = []

    def build(user):
        builds.append(user)
        time.sleep(0.05)
        d = {"user": user, "mixes": []}
        out.write_text(json.dumps(d))
        return d

    s = main.config.get().model_copy(deep=True)
    s.mixes.enabled = True
    monkeypatch.setattr(main.config, "get", lambda: s)
    monkeypatch.setattr(main.mixes, "users", lambda: ["alice"])
    monkeypatch.setattr(main.mixes, "default_user", lambda: "alice")
    monkeypatch.setattr(main.mixes, "out_path", lambda user: str(out))
    monkeypatch.setattr(main.mixes, "build", build)
    monkeypatch.setattr(main, "_mix_locks", {})

    async def run():
        return await asyncio.gather(*(main.get_mixes(u) for u in ("alice", "ALICE", None, "unknown")))

    res = asyncio.run(run())
    assert builds == ["alice"]
    assert all(r == {"user": "alice", "mixes": []} for r in res)
