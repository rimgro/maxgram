from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Sequence

from ..enums import Opcode
from ..errors import InvalidResponseError
from ..formatting import prepare_text
from ..transport import Int64
from ..types import Attachment, Element, Message, MessageViews

if TYPE_CHECKING:
    from ..client import Client


class MessagesMixin:
    async def get_history(
        self: "Client",
        chat_id: int,
        limit: int = 30,
        before: Optional[int] = None,
        after: int = 0,
    ) -> List[Message]:
        payload = await self._request(
            Opcode.GET_MESSAGES,
            {
                "chatId": Int64(chat_id),
                "from": before if before is not None else self.server_time,
                "forward": after,
                "backward": limit,
                "getMessages": True,
            },
        )
        messages = [Message.parse(data, chat_id) for data in payload.get("messages") or []]
        return sorted(messages, key=lambda message: (message.time, message.id))

    async def get_messages(self: "Client", chat_id: int, message_ids: Iterable[int]) -> List[Message]:
        payload = await self._request(
            Opcode.GET_MESSAGES_BY_ID,
            {"chatId": Int64(chat_id), "messageIds": [Int64(message_id) for message_id in message_ids]},
        )
        return [Message.parse(data, chat_id) for data in payload.get("messages") or []]

    async def get_message(self: "Client", chat_id: int, message_id: int) -> Optional[Message]:
        messages = await self.get_messages(chat_id, [message_id])
        return messages[0] if messages else None

    async def get_message_views(self: "Client", chat_id: int, message_ids: Iterable[int]) -> Dict[int, MessageViews]:
        payload = await self._request(
            Opcode.GET_MESSAGE_STATS,
            {"chatId": Int64(chat_id), "messageIds": [Int64(message_id) for message_id in message_ids], "readOnly": True},
        )
        stats = payload.get("stats")
        if not isinstance(stats, dict):
            return {}
        return {int(message_id): MessageViews.parse(data) for message_id, data in stats.items()}

    def _next_cid(self: "Client") -> int:
        cid = -int(time.time() * 1000)
        if cid >= self._last_cid:
            cid = self._last_cid - 1
        self._last_cid = cid
        return cid

    def _message_from_response(self: "Client", payload: Dict[str, Any], chat_id: int) -> Message:
        data = payload.get("message")
        if not isinstance(data, dict):
            raise InvalidResponseError("no message in response")
        return Message.parse(data, chat_id)

    async def send_message(
        self: "Client",
        chat_id: int,
        text: str = "",
        *,
        parse_mode: Optional[str] = None,
        elements: Optional[Sequence[Element]] = None,
        reply_to: Optional[int] = None,
        attachments: Sequence[Attachment] = (),
        notify: bool = True,
    ) -> Message:
        text, elements = prepare_text(text, parse_mode, elements)
        message: Dict[str, Any] = {}
        if text:
            message["text"] = text
        message["cid"] = Int64(self._next_cid())
        if text:
            message["elements"] = [element.to_request() for element in elements]
        if reply_to:
            message["link"] = {"type": "REPLY", "messageId": Int64(reply_to)}
        message["attaches"] = [attachment.to_request() for attachment in attachments]
        payload = await self._request(
            Opcode.SEND_MESSAGE,
            {"chatId": Int64(chat_id), "message": message, "notify": notify},
        )
        return self._message_from_response(payload, chat_id)

    async def forward_message(
        self: "Client",
        chat_id: int,
        from_chat_id: int,
        message_id: int,
        *,
        notify: bool = True,
    ) -> Message:
        message = {
            "cid": Int64(self._next_cid()),
            "link": {"type": "FORWARD", "messageId": Int64(message_id), "chatId": Int64(from_chat_id)},
            "attaches": [],
        }
        payload = await self._request(
            Opcode.SEND_MESSAGE,
            {"chatId": Int64(chat_id), "message": message, "notify": notify},
        )
        return self._message_from_response(payload, chat_id)

    async def edit_message(
        self: "Client",
        chat_id: int,
        message_id: int,
        text: str,
        *,
        parse_mode: Optional[str] = None,
        elements: Optional[Sequence[Element]] = None,
        attachments: Optional[Sequence[Attachment]] = None,
    ) -> Message:
        text, elements = prepare_text(text, parse_mode, elements)
        request: Dict[str, Any] = {
            "chatId": Int64(chat_id),
            "messageId": Int64(message_id),
            "text": text,
            "elements": [element.to_request() for element in elements],
        }
        if attachments is not None:
            request["attachments"] = [attachment.to_request() for attachment in attachments]
        payload = await self._request(Opcode.EDIT_MESSAGE, request)
        return self._message_from_response(payload, chat_id)

    async def delete_messages(
        self: "Client",
        chat_id: int,
        message_ids: Iterable[int],
        *,
        for_everyone: bool = True,
    ) -> None:
        await self._request(
            Opcode.DELETE_MESSAGE,
            {
                "chatId": Int64(chat_id),
                "messageIds": [Int64(message_id) for message_id in message_ids],
                "forMe": not for_everyone,
            },
        )
