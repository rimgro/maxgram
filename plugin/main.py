"""MAXgram: MAX chats inside exteraGram, standalone by default.

The plugin can either run the vendored pure-Python MAX engine in a background
thread (``standalone``) or talk to an optional ``maxgramd`` daemon
(``daemon``). All MAX views are prefixed with a ``MAX`` badge.

Elyx entry module. SDK: exteraGram plugins, Python 3.11.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

__id__ = "maxgram"
__name__ = "MAXgram"
__description__ = "MAX messenger chats with a MAX badge, embedded engine or maxgramd daemon."
__author__ = "rimgro"
__version__ = "0.2.0"
__icon__ = "exteraPlugins/1"
__app_version__ = ">=12.5.1"
__sdk_version__ = ">=1.4.5.3"
__category__ = ["chats", "integrations"]


def _bootstrap_vendor() -> Optional[str]:
    """Make the bundled engine importable before local modules load."""
    here = Path(__file__).resolve().parent
    for candidate in (here / "vendor", here.parent / "vendor"):
        if candidate.is_dir():
            path = str(candidate)
            if path not in sys.path:
                sys.path.insert(0, path)
            return path
    return None


VENDOR_DIR = _bootstrap_vendor()

from base_plugin import BasePlugin, MenuItemData, MenuItemType  # noqa: E402
from daemon_client import DEFAULT_URL, DaemonClient, DaemonError  # noqa: E402
from embedded_backend import EmbeddedBackend, EmbeddedError  # noqa: E402
from ui.settings import Divider, Header, Input, Selector, Switch, Text  # noqa: E402

BADGE = "MAX"
MODE_STANDALONE = "standalone"
MODE_DAEMON = "daemon"

# Compatibility aliases for the pre-Elyx single-file plugin tests/tools.
_DaemonClient = DaemonClient
_DaemonError = DaemonError


class MaxgramPlugin(BasePlugin):
    # ------------------------------------------------------------- lifecycle
    def on_plugin_load(self) -> None:
        self._stop_event = threading.Event()
        self._incoming: Dict[int, List[Dict[str, Any]]] = {}
        self._incoming_lock = threading.Lock()
        self._event_cursor = 0
        self._watcher: Optional[threading.Thread] = None
        self._embedded: Optional[EmbeddedBackend] = None
        self._menu_item_id = self.add_menu_item(
            MenuItemData(
                menu_type=MenuItemType.DRAWER_MENU,
                text=BADGE,
                subtext="MAX chats",
                icon="msg_list",
                on_click=self._on_max_menu,
                priority=5,
            )
        )
        if self._enabled() and self._effective_mode() == MODE_STANDALONE:
            self._start_embedded()
        self._start_watcher()
        self.logger.info("MAXgram loaded (%s mode)", self._effective_mode())

    def on_plugin_unload(self) -> None:
        stop_event = getattr(self, "_stop_event", None)
        if stop_event is not None:
            stop_event.set()
        watcher = getattr(self, "_watcher", None)
        if watcher is not None and watcher.is_alive() and watcher is not threading.current_thread():
            watcher.join(2)
        embedded = getattr(self, "_embedded", None)
        if embedded is not None:
            embedded.stop(timeout=5)
            self._embedded = None
        self.logger.info("MAXgram unloaded")

    # -------------------------------------------------------------- settings
    def create_settings(self) -> List[Any]:
        return [
            Header(text="MAXgram · MAX bridge"),
            Switch(
                key="enabled",
                text="Enable MAX",
                default=True,
                subtext="Start the MAX session and watch for messages while loaded.",
                icon="msg_settings",
            ),
            Selector(
                key="mode",
                text="Mode",
                default=0,
                items=["Standalone (engine inside the plugin)", "Daemon (maxgramd)"],
                subtext="Standalone needs a token and device ID. Daemon is the fallback.",
                icon="msg_list",
            ),
            Input(
                key="token",
                text="MAX token",
                default="",
                subtext="web.max.ru → DevTools → Application → Local Storage → __oneme_auth → token",
                icon="msg_text",
            ),
            Input(
                key="device_id",
                text="Device ID",
                default="",
                subtext="web.max.ru → Local Storage → __oneme_device_id",
                icon="msg_text",
            ),
            Input(
                key="daemon_url",
                text="Daemon URL",
                default=DEFAULT_URL,
                subtext="Only for daemon mode, e.g. http://127.0.0.1:8787",
                icon="msg_text",
            ),
            Input(
                key="api_key",
                text="Daemon API key",
                default="",
                subtext="Only for daemon mode; shown by `maxgram login`.",
                icon="msg_info",
            ),
            Text(
                text="Test connection",
                subtext="Show the embedded engine or maxgramd status",
                icon="msg_info",
                on_click=self._test_connection,
            ),
            Text(
                text="Restart MAX session",
                subtext="Stop and start the embedded engine (or reload the plugin)",
                icon="msg_settings",
                on_click=self._restart_embedded,
            ),
            Divider(text="Standalone runs pure Python in a background thread. Token/device ID are stored in plugin settings."),
        ]

    # ---------------------------------------------------------------- helpers
    def _enabled(self) -> bool:
        return bool(self.get_setting("enabled", True))

    def _mode(self) -> str:
        value = self.get_setting("mode", 0)
        if isinstance(value, str):
            return MODE_DAEMON if value.strip().lower() in ("daemon", "1") else MODE_STANDALONE
        try:
            return MODE_DAEMON if int(value) == 1 else MODE_STANDALONE
        except (TypeError, ValueError):
            return MODE_STANDALONE

    def _credentials(self) -> tuple[str, str]:
        token = str(self.get_setting("token", "") or "").strip()
        device_id = str(self.get_setting("device_id", "") or "").strip()
        return token, device_id

    def _effective_mode(self) -> str:
        if self._mode() == MODE_DAEMON:
            return MODE_DAEMON
        token, device_id = self._credentials()
        return MODE_STANDALONE if token and device_id else MODE_DAEMON

    def _client(self) -> DaemonClient:
        return DaemonClient(
            self.get_setting("daemon_url", DEFAULT_URL),
            self.get_setting("api_key", ""),
        )

    def _embedded_backend(self) -> EmbeddedBackend:
        token, device_id = self._credentials()
        backend = getattr(self, "_embedded", None)
        if backend is None or backend.token != token or backend.device_id != device_id:
            if backend is not None:
                backend.stop()
            backend = EmbeddedBackend(token, device_id)
            self._embedded = backend
        return backend

    def _start_embedded(self) -> EmbeddedBackend:
        backend = self._embedded_backend()
        if not backend.running:
            backend.start()
        return backend

    def _restart_embedded(self, view=None) -> None:
        def worker() -> None:
            backend = getattr(self, "_embedded", None)
            if backend is not None:
                backend.stop()
            self._embedded = None
            if self._enabled() and self._effective_mode() == MODE_STANDALONE:
                backend = self._start_embedded()
                backend.wait_ready(15)
                status = backend.status()
                detail = status.get("error") or status.get("state")
                self._show_message(f"{BADGE} · Session", f"MAX engine restarted: {detail}.")
            else:
                self._show_message(f"{BADGE} · Session", "Standalone mode is not active.")

        threading.Thread(target=worker, name="maxgram-restart", daemon=True).start()

    def _ui(self, func) -> None:
        from android_utils import run_on_ui_thread

        run_on_ui_thread(func)

    def _activity(self):
        from client_utils import get_last_fragment

        fragment = get_last_fragment()
        return fragment.getParentActivity() if fragment else None

    def _show_message(self, title: str, message: str) -> None:
        def show() -> None:
            activity = self._activity()
            if activity is None:
                self.logger.warning("MAXgram: no activity for dialog")
                return
            from ui.alert import AlertDialogBuilder

            builder = AlertDialogBuilder(activity)
            builder.set_title(title)
            builder.set_message(message)
            builder.set_positive_button("OK", lambda bld, which: bld.dismiss())
            builder.show()

        self._ui(show)

    # ------------------------------------------------------------ connection
    def _test_connection(self, view=None) -> None:
        def worker() -> None:
            try:
                if self._effective_mode() == MODE_STANDALONE:
                    backend = self._start_embedded()
                    backend.wait_ready(15)
                    status = backend.status()
                    me = status.get("me") or {}
                    lines = [
                        f"mode: {MODE_STANDALONE}",
                        f"state: {status.get('state')}",
                        f"connected: {status.get('connected')}",
                        f"me: {me.get('name') or '-'}",
                    ]
                    if status.get("error"):
                        lines.append(f"error: {status['error']}")
                else:
                    health = self._client().health()
                    me = health.get("me") or {}
                    lines = [
                        f"mode: {MODE_DAEMON}",
                        f"backend: {health.get('backend', '?')}",
                        f"connected: {health.get('connected')}",
                        f"me: {me.get('name') or '-'}",
                    ]
                    if health.get("error"):
                        lines.append(f"error: {health['error']}")
                self._show_message(f"{BADGE} · Connection", "\n".join(lines))
            except Exception as error:  # noqa: BLE001 - shown to the user
                self._show_message(f"{BADGE} · Connection failed", str(error))

        threading.Thread(target=worker, name="maxgram-health", daemon=True).start()

    # ------------------------------------------------------------- MAX views
    def _on_max_menu(self, context: Dict[str, Any]) -> None:
        self._show_chats()

    def _show_chats(self) -> None:
        def worker() -> None:
            try:
                if self._effective_mode() == MODE_STANDALONE:
                    backend = self._start_embedded()
                    if not backend.wait_ready(15):
                        raise EmbeddedError("MAX engine did not finish connecting")
                    status = backend.status()
                    if status.get("error"):
                        raise EmbeddedError(str(status["error"]))
                    chats = backend.chats()
                else:
                    chats = self._client().chats()
            except Exception as error:  # noqa: BLE001
                self._show_message(f"{BADGE} · Error", str(error))
                return

            def render() -> None:
                if not chats:
                    self._show_message(f"{BADGE} · Chats", "No MAX chats.")
                    return
                activity = self._activity()
                if activity is None:
                    return
                from ui.alert import AlertDialogBuilder

                builder = AlertDialogBuilder(activity)
                builder.set_title(f"{BADGE} · Chats")
                builder.set_items(
                    [self._chat_label(chat) for chat in chats],
                    lambda bld, which: self._choose_chat(bld, chats[which]),
                )
                builder.set_negative_button("Close", lambda bld, which: bld.dismiss())
                builder.show()

            self._ui(render)

        threading.Thread(target=worker, name="maxgram-chats", daemon=True).start()

    def _choose_chat(self, builder, chat: Dict[str, Any]) -> None:
        builder.dismiss()
        self._open_chat(chat)

    def _chat_label(self, chat: Dict[str, Any]) -> str:
        unread = chat.get("unread") or 0
        suffix = f" · {unread} unread" if unread else ""
        preview = ((chat.get("last_message") or {}).get("text") or "").replace("\n", " ")[:48]
        return f"{BADGE} · {chat.get('title')}{suffix} · {preview}"

    def _open_chat(self, chat: Dict[str, Any]) -> None:
        def worker() -> None:
            try:
                if self._effective_mode() == MODE_STANDALONE:
                    backend = self._start_embedded()
                    if not backend.wait_ready(15):
                        raise EmbeddedError("MAX engine did not finish connecting")
                    messages = backend.messages(chat["id"], limit=30)
                else:
                    data = self._client().messages(chat["id"], limit=30)
                    messages = data.get("messages", []) if isinstance(data, dict) else []
            except Exception as error:  # noqa: BLE001
                self._show_message(f"{BADGE} · Error", str(error))
                return
            with self._incoming_lock:
                incoming = list(self._incoming.get(int(chat["id"]), []))
            merged = {message.get("id"): message for message in messages}
            for message in incoming:
                merged[message.get("id")] = message
            ordered = sorted(
                merged.values(),
                key=lambda message: (message.get("time", 0), message.get("id", 0)),
            )
            self._ui(lambda: self._render_chat(chat, ordered))

        threading.Thread(target=worker, name="maxgram-chat", daemon=True).start()

    def _render_chat(self, chat: Dict[str, Any], messages: List[Dict[str, Any]]) -> None:
        activity = self._activity()
        if activity is None:
            return
        from ui.alert import AlertDialogBuilder

        builder = AlertDialogBuilder(activity)
        builder.set_title(f"{BADGE} · {chat.get('title')}")
        labels = [self._message_label(message) for message in messages[-25:]]
        builder.set_items(labels or [f"{BADGE} · No messages yet"], None)
        builder.set_positive_button("Send", lambda bld, which: (bld.dismiss(), self._ask_send(chat)))
        builder.set_neutral_button("Refresh", lambda bld, which: (bld.dismiss(), self._open_chat(chat)))
        builder.set_negative_button("Close", lambda bld, which: bld.dismiss())
        builder.show()

    def _message_label(self, message: Dict[str, Any]) -> str:
        text = (message.get("text") or "").replace("\n", " ")
        status = message.get("status")
        tag = " [edited]" if status == "edited" else " [deleted]" if status == "removed" else ""
        return f"{BADGE} · {message.get('sender_name') or '?'}: {text}{tag}"

    # ---------------------------------------------------------------- sending
    def _ask_send(self, chat: Dict[str, Any]) -> None:
        def show() -> None:
            activity = self._activity()
            if activity is None:
                return
            from android.widget import EditText
            from ui.alert import AlertDialogBuilder

            edit = EditText(activity)
            edit.setHint("Message text")
            builder = AlertDialogBuilder(activity)
            builder.set_title(f"{BADGE} · Send to {chat.get('title')}")
            builder.set_view(edit)

            def send(bld, which) -> None:
                text = str(edit.getText().toString())
                if not text.strip():
                    return
                bld.dismiss()
                self._send_text(chat, text)

            builder.set_positive_button("Send", send)
            builder.set_negative_button("Cancel", lambda bld, which: bld.dismiss())
            builder.show()

        self._ui(show)

    def _send_text(self, chat: Dict[str, Any], text: str) -> None:
        def worker() -> None:
            try:
                if self._effective_mode() == MODE_STANDALONE:
                    backend = self._start_embedded()
                    sent = backend.send(chat["id"], text)
                else:
                    data = self._client().send(chat["id"], text)
                    sent = data.get("message", {}) if isinstance(data, dict) else {}
                self._show_message(
                    f"{BADGE} · Sent",
                    f"To {chat.get('title')}:\n{sent.get('text', text)}",
                )
            except Exception as error:  # noqa: BLE001
                self._show_message(f"{BADGE} · Send failed", str(error))

        threading.Thread(target=worker, name="maxgram-send", daemon=True).start()

    # ------------------------------------------------------------- incoming
    def _start_watcher(self) -> None:
        if not self._enabled():
            return
        watcher = self._watcher
        if watcher is not None and watcher.is_alive():
            return
        self._watcher = threading.Thread(target=self._watch_loop, name="maxgram-watch", daemon=True)
        self._watcher.start()

    def _watch_loop(self) -> None:
        stop_event = self._stop_event
        since = self._event_cursor
        failures = 0
        while not stop_event.is_set():
            if not self._enabled():
                stop_event.wait(2)
                continue
            if self._effective_mode() == MODE_STANDALONE:
                self._pump_embedded_events()
                stop_event.wait(1)
                continue
            try:
                data = self._client().events(since=since, timeout=20)
                failures = 0
            except Exception as error:  # noqa: BLE001 - daemon may be down
                failures += 1
                self.logger.debug("MAX event poll failed: %s", error)
                stop_event.wait(min(30, 2 * failures))
                continue
            if not isinstance(data, dict):
                continue
            if data.get("reset"):
                since = 0
                continue
            since = max(since, int(data.get("cursor", since)))
            self._event_cursor = since
            for event in data.get("events", []):
                self._handle_event(event)

    def _pump_embedded_events(self) -> None:
        backend = getattr(self, "_embedded", None)
        if backend is None or not backend.running:
            return
        for event in backend.drain_events(max_items=200):
            self._handle_event(event)

    def _handle_event(self, event: Dict[str, Any]) -> None:
        event_type = event.get("type")
        if event_type not in ("message_new", "message_edit", "message_delete"):
            return
        message = event.get("message") or {}
        chat_id = message.get("chat_id")
        if chat_id is None:
            chat_id = (event.get("chat") or {}).get("id")
        if chat_id is None:
            return
        chat_id = int(chat_id)
        with self._incoming_lock:
            bucket = self._incoming.setdefault(chat_id, [])
            existing = next((item for item in bucket if item.get("id") == message.get("id")), None)
            if existing is not None:
                existing.update(message)
            else:
                bucket.append(message)
            del bucket[:-100]
        if event_type == "message_new":
            self.logger.info("MAX incoming in %s: %s", chat_id, message.get("text"))
