from __future__ import annotations

import stat

import pytest

from maxgram.config import (
    Config,
    config_path,
    ensure_api_key,
    load_config,
    save_config,
)


def test_save_creates_0600_file_and_0700_dir(tmp_path):
    target = tmp_path / "nested" / "config.json"
    config = Config(token="secret-token", device_id="device-1", api_key="key-1")

    save_config(config, target)

    assert target.exists()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
    assert "secret-token" in target.read_text()


def test_round_trip_and_unknown_fields(tmp_path):
    target = tmp_path / "config.json"
    target.write_text('{"token": "t", "device_id": "d", "port": "9999", "junk": true}')
    target.chmod(0o600)

    config = load_config(target)

    assert config.token == "t"
    assert config.device_id == "d"
    assert config.port == 9999


def test_permissive_config_is_tightened(tmp_path, caplog):
    target = tmp_path / "config.json"
    target.write_text('{"api_key": "k"}')
    target.chmod(0o644)

    load_config(target)

    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert "tightening" in caplog.text


def test_missing_config_returns_defaults(tmp_path):
    config = load_config(tmp_path / "missing.json")
    assert config.token == ""
    assert config.host == "127.0.0.1"
    assert config.port == 8787
    assert config.fake is False


def test_env_path_override(tmp_path, monkeypatch):
    target = tmp_path / "custom.json"
    monkeypatch.setenv("MAXGRAM_CONFIG", str(target))
    assert config_path() == target


def test_ensure_api_key_persists(tmp_path):
    target = tmp_path / "config.json"
    config = Config()

    key = ensure_api_key(config, target)

    assert key
    assert load_config(target).api_key == key
    # A second call keeps the same key.
    assert ensure_api_key(config, target) == key


def test_bad_config_raises(tmp_path):
    target = tmp_path / "config.json"
    target.write_text("not json")
    with pytest.raises(ValueError):
        load_config(target)
