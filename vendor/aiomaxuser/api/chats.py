from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional

from ..enums import Opcode, TypingAction
from ..transport import Int64
from ..types import Chat, ResolvedLink

if TYPE_CHECKING:
    from ..client import Client


class ChatsMixin:
    async def get_chats(self: "Client", chat_ids: Iterable[int]) -> List[Chat]:
        payload = await self._request(Opcode.GET_CHATS, {"chatIds": [Int64(chat_id) for chat_id in chat_ids]})
        chats = [Chat.parse(data) for data in payload.get("chats") or []]
        for chat in chats:
            self.chats[chat.id] = chat
        return chats

    async def get_chat(self: "Client", chat_id: int, refresh: bool = False) -> Optional[Chat]:
        if not refresh and chat_id in self.chats:
            return self.chats[chat_id]
        chats = await self.get_chats([chat_id])
        return chats[0] if chats else None

    async def open_chat(self: "Client", chat_id: int) -> None:
        await self._send(Opcode.SUBSCRIBE_CHAT, {"chatId": Int64(chat_id), "subscribe": True})

    async def close_chat(self: "Client", chat_id: int) -> None:
        await self._send(Opcode.SUBSCRIBE_CHAT, {"chatId": Int64(chat_id), "subscribe": False})

    async def mark_read(self: "Client", chat_id: int, message_id: int, time: int) -> None:
        await self._request(
            Opcode.CHAT_MARK,
            {"type": "READ_MESSAGE", "chatId": Int64(chat_id), "messageId": Int64(message_id), "mark": time},
        )

    async def read_chat(self: "Client", chat_id: int) -> None:
        messages = await self.get_history(chat_id, limit=1)
        if not messages:
            return
        last = messages[-1]
        if self.me is not None and last.sender_id == self.me.id:
            return
        await self.mark_read(chat_id, last.id, last.time)

    async def send_typing(self: "Client", chat_id: int, action: TypingAction = TypingAction.TEXT) -> None:
        await self._send(Opcode.TYPING, {"chatId": Int64(chat_id), "type": TypingAction(action).value})

    def _chat_from_response(self: "Client", payload: Dict[str, Any]) -> Chat:
        chat = Chat.parse(payload.get("chat"))
        self.chats[chat.id] = chat
        return chat

    async def pin_message(self: "Client", chat_id: int, message_id: int, notify: bool = False) -> Chat:
        payload = await self._request(
            Opcode.UPDATE_CHAT,
            {"chatId": Int64(chat_id), "notifyPin": notify, "pinMessageId": Int64(message_id)},
        )
        return self._chat_from_response(payload)

    async def unpin_message(self: "Client", chat_id: int) -> Chat:
        payload = await self._request(
            Opcode.UPDATE_CHAT,
            {"chatId": Int64(chat_id), "notifyPin": False, "pinMessageId": Int64(0)},
        )
        return self._chat_from_response(payload)

    async def _set_dont_disturb(self: "Client", chat_id: int, until: int) -> None:
        await self._request(Opcode.UPDATE_SETTINGS, {"settings": {"chats": {str(chat_id): {"dontDisturbUntil": until}}}})

    async def mute_chat(self: "Client", chat_id: int, duration: Optional[float] = None) -> None:
        await self._set_dont_disturb(chat_id, -1 if duration is None else self.server_time + int(duration * 1000))

    async def unmute_chat(self: "Client", chat_id: int) -> None:
        await self._set_dont_disturb(chat_id, 0)

    async def resolve_link(self: "Client", link: str) -> ResolvedLink:
        payload = await self._request(Opcode.RESOLVE_LINK, {"link": link})
        resolved = ResolvedLink.parse(payload)
        if resolved.chat is not None:
            self.chats.setdefault(resolved.chat.id, resolved.chat)
        return resolved
