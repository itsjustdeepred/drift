import pytest

from undertow import config


@pytest.fixture(autouse=True)
def _data(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(config, "BACKUP_FILE", tmp_path / "config.json.bak")
    monkeypatch.setattr(config, "INVALID_FILE", tmp_path / "config.json.invalid", raising=False)
    monkeypatch.setattr(config, "_cache", None)
    monkeypatch.setattr(config, "_unread", False, raising=False)


def test_saving_does_not_lose_an_invalid_config(tmp_path):
    s = config.Settings()
    s.downloads.slskd.api_key = "the-key"
    config.save(s)
    text = config.CONFIG_FILE.read_text().replace('"INFO"', '"LOUD"')      # a hand edit gone wrong
    config.CONFIG_FILE.write_text(text)
    config._cache = None                                                    # restart

    assert config.get().downloads.slskd.api_key == ""
    config.save(config.get())
    config.save(config.get())
    assert (tmp_path / "config.json.invalid").read_text() == text
    assert config.get().server.log_level == "INFO"


def test_previous_config_is_kept_as_backup(tmp_path):
    config.save(config.Settings())
    first = config.CONFIG_FILE.read_text()
    s = config.get().model_copy(deep=True)
    s.playlists.max_tracks += 1
    config.save(s)
    assert config.BACKUP_FILE.read_text() == first
    assert not (tmp_path / "config.json.invalid").exists()
