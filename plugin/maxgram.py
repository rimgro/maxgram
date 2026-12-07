"""MAXgram: MAX chats inside exteraGram, talking to a maxgramd daemon.

The daemon owns the MAX session and the native protocol; this plugin is a
small stdlib HTTP client that renders MAX chats in its own MAX-badged
dialogs. It never imports aiomaxuser.

SDK: exteraGram plugins (BasePlugin, SDK 1.4.4.3, Python 3.11).
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from base_plugin import BasePlugin, MenuItemData, MenuItemType
from ui.settings import Divider, Header, Input, Switch, Text

__id__ = "maxgram"
__name__ = "MAXgram"
__description__ = "MAX messenger chats with a MAX badge, bridged through a maxgramd daemon."
__author__ = "rimgro"
__version__ = "0.1.0"
__icon__ = "exteraPlugins/1"
__app_version__ = ">=12.5.1"
__sdk_version__ = ">=1.4.4.3"
__category__ = ["chats", "integrations"]

DEFAULT_URL = "http://127.0.0.1:8787"
BADGE = "MAX"


class _DaemonError(RuntimeError):
    pass


class _DaemonClient:
    """stdlib-only client for maxgramd (urllib, no extra imports)."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 20.0) -> None:
        url = (base_url or DEFAULT_URL).strip().rstrip("/")
        if "://" not in url:
            url = "http://" + url
        self.base_url = url
        self.api_key = (api_key or "").strip()
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        if self.api_key:
            request.add_header("Authorization", "Bearer " + self.api_key)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            try:
                detail = json.loads(detail).get("error", detail)
            except (ValueError, AttributeError):
                pass
            raise _DaemonError(f"HTTP {error.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise _DaemonError(f"Cannot reach maxgramd at {self.base_url}: {reason}") from None
        return json.loads(raw) if raw else None

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health", timeout=10)

    def chats(self) -> List[Dict[str, Any]]:
        data = self._request("GET", "/chats")
        return data.get("chats", []) if isinstance(data, dict) else []

    def messages(self, chat_id: int, limit: int = 30) -> Dict[str, Any]:
        return self._request(
            "GET",
            f"/chats/{int(chat_id)}/messages",
            params={"limit": int(limit)},
        )

    def send(self, chat_id: int, text: str) -> Dict[str, Any]:
        return self._request("POST", f"/chats/{int(chat_id)}/messages", payload={"text": text})

    def events(self, since: int = 0, timeout: float = 20.0) -> Dict[str, Any]:
        return self._request(
            "GET",
            "/events",
            params={"since": int(since), "timeout": float(timeout)},
            timeout=float(timeout) + 10,
        )


class MaxgramPlugin(BasePlugin):
    # ------------------------------------------------------------- lifecycle
    def on_plugin_load(self) -> None:
        self._stop_event = threading.Event()
        self._incoming: Dict[int, List[Dict[str, Any]]] = {}
        self._incoming_lock = threading.Lock()
        self._event_cursor = 0
        self._watcher: Optional[threading.Thread] = None
        self._menu_item_id = self.add_menu_item(
            MenuItemData(
                menu_type=MenuItemType.DRAWER_MENU,
                text=BADGE,
                subtext="MAX chats via maxgramd",
                icon="msg_list",
                on_click=self._on_max_menu,
                priority=5,
            )
        )
        self._start_watcher()
        self.logger.info("MAXgram loaded")

    def on_plugin_unload(self) -> None:
        stop_event = getattr(self, "_stop_event", None)
        if stop_event is not None:
            stop_event.set()
        self.logger.info("MAXgram unloaded")

    # -------------------------------------------------------------- settings
    def create_settings(self) -> List[Any]:
        return [
            Header(text="MAXgram · MAX bridge"),
            Switch(
                key="enabled",
                text="Enable MAX",
                default=True,
                subtext="Watch MAX events while the plugin is loaded.",
                icon="msg_settings",
            ),
            Input(
                key="daemon_url",
                text="Daemon URL",
                default=DEFAULT_URL,
                subtext="Where maxgramd listens, e.g. http://127.0.0.1:8787",
                icon="msg_text",
            ),
            Input(
                key="api_key",
                text="API key",
                default="",
                subtext="Shown by `maxgram login` or stored in ~/.config/maxgram/config.json",
                icon="msg_info",
            ),
            Text(
                text="Test connection",
                subtext="Ping maxgramd and show MAX status",
                icon="msg_info",
                on_click=self._test_connection,
            ),
            Divider(text="The daemon keeps the MAX session; this plugin only talks HTTP."),
        ]

    # ---------------------------------------------------------------- helpers
    def _enabled(self) -> bool:
        return bool(self.get_setting("enabled", True))

    def _client(self) -> _DaemonClient:
        return _DaemonClient(
            self.get_setting("daemon_url", DEFAULT_URL),
            self.get_setting("api_key", ""),
        )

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
                health = self._client().health()
                me = health.get("me") or {}
                lines = [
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
                data = self._client().messages(chat["id"], limit=30)
            except Exception as error:  # noqa: BLE001
                self._show_message(f"{BADGE} · Error", str(error))
                return
            messages = data.get("messages", []) if isinstance(data, dict) else []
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

    def _handle_event(self, event: Dict[str, Any]) -> None:
        if event.get("type") != "message_new":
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
            if any(item.get("id") == message.get("id") for item in bucket):
                return
            bucket.append(message)
            del bucket[:-100]
        self.logger.info("MAX incoming in %s: %s", chat_id, message.get("text"))
