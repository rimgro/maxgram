"""Configuration for maxgramd and the CLI.

The config lives at ``~/.config/maxgram/config.json`` by default
(``$XDG_CONFIG_HOME/maxgram/config.json`` when XDG is set) and is always
written with mode ``0600``. ``MAXGRAM_CONFIG`` overrides the path, which is
what the tests use.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import stat
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

CONFIG_ENV = "MAXGRAM_CONFIG"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787

# Fields that must never be printed or logged.
SECRET_FIELDS = ("token", "api_key")


def config_path() -> Path:
    """Return the active config path (``MAXGRAM_CONFIG`` wins)."""
    override = os.environ.get(CONFIG_ENV)
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / "maxgram" / "config.json"


@dataclass
class Config:
    token: str = ""
    device_id: str = ""
    api_key: str = ""
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    fake: bool = False

    def public_dict(self) -> dict[str, Any]:
        """Config without secrets, safe to log."""
        data = asdict(self)
        for key in SECRET_FIELDS:
            if data.get(key):
                data[key] = "***"
        return data


def generate_api_key() -> str:
    return secrets.token_urlsafe(32)


def load_config(path: Optional[Path] = None) -> Config:
    """Load the config, tightening permissions if the file is too open."""
    target = Path(path) if path is not None else config_path()
    if not target.exists():
        return Config()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read config {target}: {error}") from error
    if not isinstance(raw, dict):
        raise ValueError(f"config {target} must contain a JSON object")

    known = {field.name for field in fields(Config)}
    values = {key: value for key, value in raw.items() if key in known}
    if "port" in values:
        try:
            values["port"] = int(values["port"])
        except (TypeError, ValueError):
            values.pop("port")
    config = Config(**values)

    _tighten_permissions(target)
    return config


def save_config(config: Config, path: Optional[Path] = None) -> Path:
    """Atomically write the config with ``0600`` permissions."""
    target = Path(path) if path is not None else config_path()
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    try:
        parent.chmod(0o700)
    except OSError:
        pass

    payload = json.dumps(asdict(config), indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", dir=str(parent), text=True)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise

    # os.replace keeps the mode, but be explicit in case of odd umasks/filesystems.
    target.chmod(0o600)
    return target


def ensure_api_key(config: Config, path: Optional[Path] = None) -> str:
    """Return the API key, generating and persisting one when missing."""
    if not config.api_key:
        config.api_key = generate_api_key()
        save_config(config, path)
    return config.api_key


def resolve_api_key(config: Config) -> str:
    return os.environ.get("MAXGRAM_API_KEY") or config.api_key


def resolve_base_url(config: Config) -> str:
    override = os.environ.get("MAXGRAM_URL")
    if override:
        return override.rstrip("/")
    return f"http://{config.host}:{config.port}"


def _tighten_permissions(path: Path) -> None:
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return
    if mode & 0o077:
        logger.warning("Config %s has mode %o; tightening to 0600", path, mode)
        try:
            path.chmod(0o600)
        except OSError as error:
            logger.warning("Could not chmod %s: %s", path, error)
