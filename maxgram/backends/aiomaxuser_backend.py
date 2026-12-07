"""MAX engine adapter built on the vendored ``aiomaxuser`` engine.

Importing ``maxgram`` appends the repository ``vendor/`` directory to
``sys.path``, so the pure-Python engine is available from a checkout or an
editable install without a separate package. The import stays lazy so the
daemon, CLI, tests, and the fake backend keep working without it.
"""

from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional

from .. import VENDOR_PATH
from .base import Backend, BackendNotConnected, Chat, Message


def import_engine():
    """Import the bundled engine, preferring ``vendor/`` over a site package.

    ``maxgram`` appends ``vendor/`` to ``sys.path`` so normal user packages keep
    priority. The engine itself is different: a stale PyPI copy may use newer
    syntax or native modules, so it is imported with ``vendor/`` temporarily
    first. The original path order is restored afterwards.
    """
    if VENDOR_PATH:
        original = list(sys.path)
        try:
            if VENDOR_PATH in sys.path:
                sys.path.remove(VENDOR_PATH)
            sys.path.insert(0, VENDOR_PATH)
            from aiomaxuser import Client, Config as MaxConfig

            return Client, MaxConfig
        finally:
            sys.path[:] = original
    from aiomaxuser import Client, Config as MaxConfig

    return Client, MaxConfig


class AIMaxUserBackend(Backend):
    name = "aiomaxuser"

    def __init__(self, token: str, device_id: str, chats_count: int = 40) -> None:
        super().__init__()
        self._token = token
        self._device_id = device_id
        self._chats_count = chats_count
        self._client: Any = None

    # ------------------------------------------------------------------ life
    async def start(self) -> None:
        if not self._token or not self._device_id:
            raise BackendNotConnected("MAX token/device_id are missing; run `maxgram login`")

        try:
            Client, MaxConfig = import_engine()
        except ImportError as error:  # pragma: no cover - depends on environment
            raise BackendNotConnected(
                "aiomaxuser is unavailable; run maxgram from a checkout/editable "
                "install so the bundled vendor/ engine is on sys.path"
            ) from error

        client = Client(MaxConfig(token=self._token, device_id=self._device_id, chats_count=self._chats_count))
        client.on_message(self._handle_message)
        client.on_message_edit(self._handle_message_edit)
        client.on_message_delete(self._handle_message_delete)
        client.on_connect(self._handle_connect)
        client.on_disconnect(self._handle_disconnect)
        await client.start()
        self._client = client
        self._connected = True

    async def stop(self) -> None:
        client, self._client = self._client, None
        self._connected = False
        if client is not None:
            await client.stop()

    async def me(self) -> Optional[Dict[str, Any]]:
        client = self._client
        if client is None or client.me is None:
            return None
        return {
            "id": client.me.id,
            "name": client.me.full_name,
            "username": None,
        }

    # --------------------------------------------------------------- events
    async def _handle_connect(self) -> None:
        self._connected = True
        await self._emit("status", {"connected": True, "backend": self.name})

    async def _handle_disconnect(self, reason: str = "") -> None:
        self._connected = False
        await self._emit("status", {"connected": False, "backend": self.name, "reason": reason})

    async def _handle_message(self, message: Any) -> None:
        await self._emit_message("message_new", message)

    async def _handle_message_edit(self, message: Any) -> None:
        await self._emit_message("message_edit", message)

    async def _handle_message_delete(self, message: Any) -> None:
        await self._emit_message("message_delete", message)

    async def _emit_message(self, event_type: str, message: Any) -> None:
        chat = self._chat_summary(message.chat_id)
        await self._emit(event_type, {"chat": chat.to_dict(), "message": self._convert_message(message).to_dict()})

    # ---------------------------------------------------------------- chats
    async def list_chats(self) -> List[Chat]:
        client = self._require_client()
        chats = [self._convert_chat(chat) for chat in client.chats.values()]
        chats.sort(key=lambda chat: (chat.last_message.time if chat.last_message else 0), reverse=True)
        return chats

    async def get_messages(self, chat_id: int, limit: int = 30) -> List[Message]:
        client = self._require_client()
        try:
            await client.open_chat(chat_id)
        except Exception:
            # Subscription is best-effort; history can still work without it.
            pass
        messages = await client.get_history(chat_id, limit=limit)
        return [self._convert_message(message) for message in messages]

    async def send_message(self, chat_id: int, text: str) -> Message:
        client = self._require_client()
        message = await client.send_message(chat_id, text)
        return self._convert_message(message)

    # -------------------------------------------------------------- convert
    def _require_client(self) -> Any:
        if self._client is None or not self._connected:
            raise BackendNotConnected("MAX backend is not connected")
        return self._client

    def _convert_chat(self, chat: Any) -> Chat:
        raw = getattr(chat, "raw", {}) or {}
        unread = raw.get("unread") or raw.get("unreadCount") or 0
        try:
            unread = int(unread)
        except (TypeError, ValueError):
            unread = 0
        return Chat(
            id=chat.id,
            title=chat.title or f"Chat {chat.id}",
            type=chat.type.value if hasattr(chat.type, "value") else str(chat.type),
            unread=unread,
            last_message=self._convert_message(chat.last_message) if chat.last_message else None,
        )

    def _chat_summary(self, chat_id: int) -> Chat:
        client = self._client
        if client is not None:
            existing = client.chats.get(chat_id)
            if existing is not None:
                return self._convert_chat(existing)
        return Chat(id=chat_id, title=f"Chat {chat_id}")

    def _convert_message(self, message: Any) -> Message:
        me_id = getattr(getattr(self._client, "me", None), "id", None)
        if me_id is not None and message.sender_id == me_id:
            sender_name = "You"
        elif message.sender_id:
            sender_name = f"User {message.sender_id}"
        else:
            sender_name = "MAX"
        status = getattr(message.status, "value", "NORMAL").lower()
        return Message(
            id=message.id,
            chat_id=message.chat_id,
            sender_id=message.sender_id,
            sender_name=sender_name,
            text=message.text or "",
            time=message.time,
            status=status,
        )
