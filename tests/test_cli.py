from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path

from maxgram.cli import ApiClient, _print_event, main
from maxgram.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def test_help_smoke():
    proc = subprocess.run(
        [sys.executable, "-m", "maxgram", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert "daemon" in proc.stdout
    assert "login" in proc.stdout
    assert "watch" in proc.stdout


def test_login_saves_0600_config(tmp_path, monkeypatch, capsys):
    target = tmp_path / "maxgram" / "config.json"
    monkeypatch.setenv("MAXGRAM_CONFIG", str(target))

    code = main(["login", "--token", "tok", "--device-id", "dev", "--api-key", "key-123"])

    assert code == 0
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    config = load_config()
    assert config.token == "tok"
    assert config.device_id == "dev"
    assert config.api_key == "key-123"
    output = capsys.readouterr().out
    assert "key-123" in output
    assert "tok" not in output


def test_login_generates_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("MAXGRAM_CONFIG", str(tmp_path / "config.json"))
    assert main(["login", "--token", "tok", "--device-id", "dev"]) == 0
    assert load_config().api_key


def test_chats_and_send_against_daemon(daemon_server, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAXGRAM_CONFIG", str(tmp_path / "empty.json"))

    assert main(["chats", "--url", daemon_server.url, "--api-key", "test-key"]) == 0
    output = capsys.readouterr().out
    assert "MAX Support" in output

    assert main(["send", "1", "hello cli", "--url", daemon_server.url, "--api-key", "test-key"]) == 0
    output = capsys.readouterr().out
    assert "Sent MAX message" in output

    client = ApiClient(daemon_server.url, "test-key")
    history = client.get("/chats/1/messages?limit=200")
    assert history["messages"][-1]["text"] == "hello cli"


def test_missing_api_key_fails_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAXGRAM_CONFIG", str(tmp_path / "empty.json"))
    monkeypatch.delenv("MAXGRAM_API_KEY", raising=False)

    code = main(["chats", "--url", "http://127.0.0.1:1"])

    assert code == 1
    assert "API key" in capsys.readouterr().err


def test_print_event_formats_status_and_message():
    _print_event({"cursor": 1, "type": "status", "connected": True})
    _print_event(
        {
            "cursor": 2,
            "type": "message_new",
            "chat": {"title": "Alice"},
            "message": {"sender_name": "Alice", "text": "hi"},
        }
    )
