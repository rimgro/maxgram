"""Beta: expose MAX chats as virtual dialogs in Telegram's main list.

The dialogs are synthetic ``TLRPC`` objects with reserved user ids. They live
only in memory: Telegram never sees them on the network. A click on such a row
is intercepted in ``DialogsActivity`` and routed to the plugin's MAX chat view.

Everything is defensive: hook or object failures are logged and never crash the
app. The feature is off by default.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional

VIRTUAL_ID_BASE = 4_000_000_000_000
BADGE = "MAX"


class VirtualChats:
    def __init__(self, plugin: Any, chat_loader: Callable[[], List[Dict[str, Any]]]) -> None:
        self.plugin = plugin
        self.chat_loader = chat_loader
        self.logger = plugin.logger
        self._fake: Dict[int, Dict[str, Any]] = {}
        self._users: Dict[int, Any] = {}
        self._dialogs: Dict[int, Any] = {}
        self._messages: Dict[int, Any] = {}
        self._unhooks: List[Any] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._installed = False

    # ------------------------------------------------------------------ lifecycle
    def install(self) -> None:
        if self._installed:
            return
        try:
            from base_plugin import MethodHook
            from hook_utils import find_class
        except Exception:  # pragma: no cover - only on device
            self.logger.exception("MAX virtual chats: hook SDK unavailable")
            return

        manager = self

        class GetDialogsHook(MethodHook):
            def after_hooked_method(self, param):
                try:
                    if int(param.args[0]) != 0:
                        return
                    result = param.getResult()
                    if result is not None:
                        manager._append_dialogs(result)
                except Exception:
                    manager.logger.exception("MAX virtual chats: getDialogs hook")

        class GetUserHook(MethodHook):
            def before_hooked_method(self, param):
                try:
                    uid = int(param.args[0])
                except (TypeError, ValueError):
                    return
                try:
                    user = manager._users.get(uid)
                    if user is not None:
                        param.setResult(user)
                except Exception:
                    manager.logger.exception("MAX virtual chats: getUser hook")

        class ClickHook(MethodHook):
            def before_hooked_method(self, param):
                try:
                    if manager._intercept_click(param):
                        param.setResult(None)
                except Exception:
                    manager.logger.exception("MAX virtual chats: click hook")

        try:
            controllers = find_class("org.telegram.messenger.MessagesController")
            self._unhooks += self.plugin.hook_all_methods(controllers, "getDialogs", GetDialogsHook()) or []
            self._unhooks += self.plugin.hook_all_methods(controllers, "getUser", GetUserHook()) or []

            dialogs = find_class("org.telegram.ui.DialogsActivity")
            self._unhooks += self.plugin.hook_all_methods(dialogs, "onItemClick", ClickHook()) or []
        except Exception:
            self.logger.exception("MAX virtual chats: failed to install hooks")
            self._unhooks = []
            return

        self._installed = True
        self._start_sync()
        self.logger.info("MAX virtual chats enabled (%d hooks)", len(self._unhooks))

    def uninstall(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(2)
        self._thread = None

        for hook in self._unhooks:
            try:
                self.plugin.unhook_method(hook)
            except Exception:
                pass
        self._unhooks = []
        self._installed = False

        try:
            self._remove_all()
        except Exception:
            self.logger.exception("MAX virtual chats: cleanup")
        self._refresh()
        self.logger.info("MAX virtual chats disabled")

    # --------------------------------------------------------------------- sync
    def _start_sync(self) -> None:
        self._stop.clear()
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._sync_loop, name="maxgram-virtual", daemon=True)
        self._thread.start()

    def _sync_loop(self) -> None:
        while not self._stop.is_set():
            try:
                chats = self.chat_loader() or []
                if chats:
                    try:
                        from android_utils import run_on_ui_thread

                        run_on_ui_thread(lambda: self._safe_sync(chats))
                    except Exception:
                        self._safe_sync(chats)
            except Exception:
                self.logger.exception("MAX virtual chats: sync")
            self._stop.wait(30)

    def _safe_sync(self, chats: List[Dict[str, Any]]) -> None:
        try:
            self.sync(chats)
        except Exception:
            self.logger.exception("MAX virtual chats: apply sync")

    def sync(self, chats: List[Dict[str, Any]]) -> None:
        from org.telegram.messenger import MessageObject, MessagesController, UserConfig
        from org.telegram.tgnet import TLRPC

        account = UserConfig.selectedAccount
        controller = MessagesController.getInstance(account)
        now = int(time.time() * 1000)

        new_fake: Dict[int, Dict[str, Any]] = {}
        new_users: Dict[int, Any] = {}
        new_dialogs: Dict[int, Any] = {}
        new_messages: Dict[int, Any] = {}

        for index, chat in enumerate(chats):
            fake_id = VIRTUAL_ID_BASE + index
            new_fake[fake_id] = chat
            new_users[fake_id] = self._make_user(TLRPC, fake_id, chat)
            dialog, message = self._make_dialog(TLRPC, fake_id, chat, now)
            new_dialogs[fake_id] = dialog
            if message is not None:
                try:
                    objects = self._java_list()
                    objects.add(MessageObject(account, message, False, False))
                    new_messages[fake_id] = objects
                except Exception:
                    pass

        with self._lock:
            stale = set(self._fake) - set(new_fake)
            self._fake = new_fake
            self._users = new_users
            self._dialogs = new_dialogs
            self._messages = new_messages

        for fake_id in stale:
            try:
                controller.dialogs_dict.remove(fake_id)
                controller.dialogMessage.remove(fake_id)
            except Exception:
                pass
        self._remove_stale_from_list(controller, stale)

        for fake_id, user in new_users.items():
            try:
                controller.putUser(user, False)
                controller.dialogs_dict.put(fake_id, new_dialogs[fake_id])
                if fake_id in new_messages:
                    controller.dialogMessage.put(fake_id, new_messages[fake_id])
            except Exception:
                self.logger.exception("MAX virtual chats: put fake %s", fake_id)

        self._refresh()

    def _make_user(self, TLRPC: Any, fake_id: int, chat: Dict[str, Any]) -> Any:
        user = TLRPC.TL_user()
        user.id = fake_id
        user.first_name = f"{BADGE} · {chat.get('title') or 'MAX chat'}"
        user.last_name = ""
        user.username = None
        user.phone = None
        user.bot = False
        user.verified = False
        user.self = False
        user.min = False
        user.access_hash = 0
        try:
            user.photo = TLRPC.TL_userProfilePhotoEmpty()
        except Exception:
            pass
        return user

    def _make_dialog(self, TLRPC: Any, fake_id: int, chat: Dict[str, Any], now: int) -> Any:
        dialog = TLRPC.TL_dialog()
        dialog.id = fake_id
        for name, value in (
            ("folder_id", 0),
            ("unread_count", int(chat.get("unread") or 0)),
            ("unread_mentions_count", 0),
            ("unread_reactions_count", 0),
            ("unread_poll_votes_count", 0),
            ("pinned", False),
            ("unread_mark", False),
            ("read_inbox_max_id", 0),
            ("read_outbox_max_id", 0),
            ("top_message", 1),
            ("last_message_date", now // 1000),
        ):
            try:
                setattr(dialog, name, value)
            except Exception:
                pass

        preview = ((chat.get("last_message") or {}).get("text") or "").replace("\n", " ")
        message = None
        try:
            message = TLRPC.TL_message()
            for name, value in (
                ("id", 1),
                ("dialog_id", fake_id),
                ("date", now // 1000),
                ("out", False),
                ("flags", 0),
                ("message", f"{BADGE}: {preview}" if preview else BADGE),
            ):
                try:
                    setattr(message, name, value)
                except Exception:
                    pass
            try:
                message.peer_id = TLRPC.TL_peerUser()
                message.peer_id.user_id = fake_id
                message.from_id = TLRPC.TL_peerUser()
                message.from_id.user_id = fake_id
            except Exception:
                pass
            try:
                dialog.last_message = message
            except Exception:
                pass
        except Exception:
            message = None
        return dialog, message

    @staticmethod
    def _java_list() -> Any:
        from java.util import ArrayList

        return ArrayList()

    # ------------------------------------------------------------------- hooks
    def _append_dialogs(self, result: Any) -> None:
        with self._lock:
            dialogs = list(self._dialogs.items())
        existing = set()
        for i in range(result.size()):
            try:
                existing.add(int(result.get(i).id))
            except Exception:
                pass
        for fake_id, dialog in dialogs:
            if fake_id not in existing:
                result.add(dialog)

    def _intercept_click(self, param: Any) -> bool:
        args = param.args
        if len(args) < 3:
            return False
        adapter = args[2]
        try:
            position = int(args[1])
            item = adapter.getItem(position)
            fake_id = int(getattr(item, "id", 0) or 0)
        except Exception:
            return False
        with self._lock:
            chat = self._fake.get(fake_id)
        if chat is None:
            return False
        self.plugin._open_virtual_chat(chat)
        return True

    # ---------------------------------------------------------------- cleanup
    def _remove_stale_from_list(self, controller: Any, stale: set) -> None:
        if not stale:
            return
        try:
            dialogs = controller.getDialogs(0)
        except Exception:
            return
        for i in range(dialogs.size() - 1, -1, -1):
            try:
                if int(dialogs.get(i).id) in stale:
                    dialogs.remove(i)
            except Exception:
                pass

    def _remove_all(self) -> None:
        from org.telegram.messenger import MessagesController, UserConfig

        controller = MessagesController.getInstance(UserConfig.selectedAccount)
        with self._lock:
            ids = set(self._fake)
            self._fake = {}
            self._users = {}
            self._dialogs = {}
            self._messages = {}
        for fake_id in ids:
            try:
                controller.dialogs_dict.remove(fake_id)
                controller.dialogMessage.remove(fake_id)
            except Exception:
                pass
        self._remove_stale_from_list(controller, ids)

    def _refresh(self) -> None:
        try:
            from android_utils import run_on_ui_thread
            from org.telegram.messenger import NotificationCenter, UserConfig

            center = NotificationCenter.getInstance(UserConfig.selectedAccount)
            run_on_ui_thread(lambda: center.postNotificationName(NotificationCenter.dialogsNeedReload, True))
        except Exception:
            self.logger.exception("MAX virtual chats: refresh")
