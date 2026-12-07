"""The vendored engine is a package; the Elyx entry module has no ``__file__``."""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"


def test_vendor_engine_imports_as_a_package():
    from vendor import maxgram_lz4, msgpack  # noqa: F401
    from vendor.aiomaxuser import Client, Config  # noqa: F401
    from vendor.aiomaxuser.transport import protocol

    assert protocol.PROTOCOL_VERSION == 10


def test_plugin_sources_do_not_use_file_or_syspath_bootstrap():
    for name in ("main.py", "embedded_backend.py"):
        source = (PLUGIN / name).read_text(encoding="utf-8")
        assert "__file__" not in source, name
        assert "sys.path" not in source, name
        assert "bootstrap_vendor" not in source, name


def test_entry_module_executes_without_file(monkeypatch):
    """Reproduce Elyx loading main.py as a module without ``__file__``."""

    class BasePlugin:
        pass

    class Setting:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    base_plugin = types.ModuleType("base_plugin")
    base_plugin.BasePlugin = BasePlugin
    base_plugin.MenuItemData = lambda **kwargs: kwargs
    base_plugin.MenuItemType = type("MenuItemType", (), {"DRAWER_MENU": "drawer"})

    settings = types.ModuleType("ui.settings")
    for name in ("Divider", "Header", "Input", "Selector", "Switch", "Text"):
        setattr(settings, name, Setting)

    daemon_client = types.ModuleType("daemon_client")
    daemon_client.DEFAULT_URL = "http://127.0.0.1:8787"
    daemon_client.DaemonClient = type("DaemonClient", (), {})
    daemon_client.DaemonError = type("DaemonError", (Exception,), {})

    embedded = types.ModuleType("embedded_backend")
    embedded.EmbeddedBackend = type("EmbeddedBackend", (), {})
    embedded.EmbeddedError = type("EmbeddedError", (Exception,), {})

    monkeypatch.setitem(sys.modules, "base_plugin", base_plugin)
    monkeypatch.setitem(sys.modules, "ui.settings", settings)
    monkeypatch.setitem(sys.modules, "daemon_client", daemon_client)
    monkeypatch.setitem(sys.modules, "embedded_backend", embedded)

    source = (PLUGIN / "main.py").read_text(encoding="utf-8")
    namespace = {"__name__": "ElyxPlugins.maxgram.main", "__package__": "ElyxPlugins.maxgram"}
    exec(compile(source, str(PLUGIN / "main.py"), "exec"), namespace)

    assert "MaxgramPlugin" in namespace


def test_embedded_factory_imports_vendor_without_syspath():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "maxgram_embedded_for_test", PLUGIN / "embedded_backend.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    client = module.default_client_factory("token", "device")
    assert client is not None
    assert client.__class__.__module__.startswith("vendor.aiomaxuser")
