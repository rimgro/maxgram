from __future__ import annotations

import ast
import importlib.util
import json
import logging
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "plugin"
PLUGIN_PATH = PLUGIN_DIR / "main.py"

if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))


def _metadata(source: str) -> dict:
    values = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return values


def _top_level_constants(path: Path) -> dict:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith((" ", "#", "\t")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip('"')
    return values


def test_plugin_compiles_and_has_metadata():
    source = PLUGIN_PATH.read_text(encoding="utf-8")
    compile(source, str(PLUGIN_PATH), "exec")
    values = _metadata(source)
    assert values["__id__"] == "maxgram"
    assert values["__name__"] == "MAXgram"
    assert values["__version__"]
    assert values["__sdk_version__"].startswith(">=")
    assert values["__app_version__"].startswith(">=")

    tree = ast.parse(source)
    assert any(
        isinstance(node, ast.ClassDef)
        and any(getattr(base, "id", None) == "BasePlugin" for base in node.bases)
        for node in tree.body
    )


def test_elyx_refmap_and_metadata():
    refmap = _top_level_constants(PLUGIN_DIR / "refmap.yml")
    assert refmap["main"] == "main.py"
    assert refmap["metainfo"] == "metainfo.yml"

    metainfo = _top_level_constants(PLUGIN_DIR / "metainfo.yml")
    assert metainfo["id"] == "maxgram"
    assert metainfo["name"] == "MAXgram"
    assert "websockets>=15" in metainfo["requirements"]
    assert "httpx>=0.27" in metainfo["requirements"]
    assert "certifi" in metainfo["requirements"]


def test_engine_is_imported_lazily_and_only_inside_the_embedded_backend():
    main_tree = ast.parse(PLUGIN_PATH.read_text(encoding="utf-8"))
    assert not _has_import(main_tree, "vendor")

    embedded_tree = ast.parse((PLUGIN_DIR / "embedded_backend.py").read_text(encoding="utf-8"))
    assert not _has_import(embedded_tree, "vendor", top_level_only=True)
    assert _has_import(embedded_tree, "vendor")


def _has_import(tree: ast.AST, module: str, top_level_only: bool = False) -> bool:
    nodes = tree.body if top_level_only else list(ast.walk(tree))
    for node in nodes:
        if isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == module for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == module:
            return True
    return False


def _install_sdk_stubs(monkeypatch) -> None:
    base = types.ModuleType("base_plugin")

    class BasePlugin:
        def __init__(self):
            self._settings = {}
            self.logger = logging.getLogger("maxgram-plugin-test")
            self.menu_items = []

        def get_setting(self, key, default=None):
            return self._settings.get(key, default)

        def set_setting(self, key, value, reload_settings=False):
            self._settings[key] = value

        def add_menu_item(self, item):
            self.menu_items.append(item)
            return "menu-1"

        def remove_menu_item(self, item_id):
            pass

    class MenuItemData:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class MenuItemType:
        DRAWER_MENU = "drawer"

    base.BasePlugin = BasePlugin
    base.MenuItemData = MenuItemData
    base.MenuItemType = MenuItemType
    monkeypatch.setitem(sys.modules, "base_plugin", base)

    ui = types.ModuleType("ui")
    settings = types.ModuleType("ui.settings")

    class Setting:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    for name in ("Header", "Divider", "Switch", "Input", "Selector", "Text", "EditText"):
        setattr(settings, name, type(name, (Setting,), {}))
    ui.settings = settings
    monkeypatch.setitem(sys.modules, "ui", ui)
    monkeypatch.setitem(sys.modules, "ui.settings", settings)


def _load_plugin():
    spec = importlib.util.spec_from_file_location("maxgram_plugin_under_test", PLUGIN_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_plugin_loads_with_sdk_stubs_and_builds_settings(monkeypatch):
    _install_sdk_stubs(monkeypatch)
    module = _load_plugin()
    plugin = module.MaxgramPlugin()
    plugin.set_setting("enabled", False)

    plugin.on_plugin_load()

    assert plugin.menu_items[0].text == "MAX"
    assert plugin.menu_items[0].menu_type == "drawer"
    assert plugin.menu_items[1].text == "MAX settings"
    keys = {getattr(item, "key", None) for item in plugin.create_settings()}
    assert {"enabled", "mode", "token", "device_id", "daemon_url", "api_key"} <= keys

    plugin.on_plugin_unload()


def test_settings_are_reachable_from_the_drawer(monkeypatch):
    _install_sdk_stubs(monkeypatch)

    class Activity:
        pass

    class Fragment:
        def getParentActivity(self):  # noqa: N802 - Java API
            return Activity()

    client_utils = types.ModuleType("client_utils")
    client_utils.get_last_fragment = lambda: Fragment()
    monkeypatch.setitem(sys.modules, "client_utils", client_utils)

    android_utils = types.ModuleType("android_utils")
    android_utils.run_on_ui_thread = lambda func, delay=0: func()
    monkeypatch.setitem(sys.modules, "android_utils", android_utils)

    class FakeBuilder:
        instances = []

        def __init__(self, activity):
            self.activity = activity
            self.items = []
            self.shown = False
            FakeBuilder.instances.append(self)

        def set_title(self, title):
            self.title = title
            return self

        def set_message(self, message):
            self.message = message
            return self

        def set_items(self, items, listener=None):
            self.items = list(items)
            self.listener = listener
            return self

        def set_negative_button(self, text, listener=None):
            self.negative = text
            return self

        def set_positive_button(self, text, listener=None):
            self.positive = text
            return self

        def set_neutral_button(self, text, listener=None):
            self.neutral = text
            return self

        def show(self):
            self.shown = True
            return self

        def dismiss(self):
            pass

    alert = types.ModuleType("ui.alert")
    alert.AlertDialogBuilder = FakeBuilder
    sys.modules["ui"].alert = alert
    monkeypatch.setitem(sys.modules, "ui.alert", alert)

    module = _load_plugin()
    plugin = module.MaxgramPlugin()
    plugin.set_setting("enabled", False)
    plugin.set_setting("token", "tok")
    plugin.set_setting("device_id", "dev")
    plugin.on_plugin_load()

    assert [item.text for item in plugin.menu_items][:2] == ["MAX", "MAX settings"]

    FakeBuilder.instances.clear()
    plugin._open_settings_dialog()
    assert FakeBuilder.instances
    assert FakeBuilder.instances[-1].items[0] == "Set MAX token"
    assert FakeBuilder.instances[-1].shown

    plugin.on_plugin_unload()


def test_effective_mode_uses_standalone_only_with_credentials(monkeypatch):
    _install_sdk_stubs(monkeypatch)
    module = _load_plugin()
    plugin = module.MaxgramPlugin()

    plugin.set_setting("mode", 0)
    assert plugin._effective_mode() == "daemon"

    plugin.set_setting("token", "tok")
    plugin.set_setting("device_id", "dev")
    assert plugin._effective_mode() == "standalone"

    plugin.set_setting("mode", 1)
    assert plugin._effective_mode() == "daemon"

    plugin.set_setting("mode", "daemon")
    assert plugin._effective_mode() == "daemon"
    plugin.set_setting("mode", "standalone")
    assert plugin._effective_mode() == "standalone"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server API
        if self.path == "/health":
            body = json.dumps({"ok": True, "auth": self.headers.get("Authorization")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = json.dumps({"error": "unauthorized"}).encode()
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def http_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(5)


def test_daemon_client_uses_bearer_auth(monkeypatch, http_server):
    _install_sdk_stubs(monkeypatch)
    module = _load_plugin()

    client = module.DaemonClient(http_server, "secret-key")
    health = client.health()

    assert health["ok"] is True
    assert health["auth"] == "Bearer secret-key"


def test_daemon_client_surfaces_http_errors(monkeypatch, http_server):
    _install_sdk_stubs(monkeypatch)
    module = _load_plugin()

    with pytest.raises(module.DaemonError, match="unauthorized"):
        module.DaemonClient(http_server, "wrong").chats()


def test_daemon_client_normalizes_url_and_surfaces_connection_errors(monkeypatch):
    _install_sdk_stubs(monkeypatch)
    module = _load_plugin()

    client = module.DaemonClient("127.0.0.1:1", "key")
    assert client.base_url == "http://127.0.0.1:1"
    with pytest.raises(module.DaemonError, match="Cannot reach maxgramd"):
        client.health()
