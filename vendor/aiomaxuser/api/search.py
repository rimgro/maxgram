from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Optional

from ..enums import Opcode
from ..transport import Int64
from ..types import Chat, FoundMessage, GlobalSearch, MessageSearch, User

if TYPE_CHECKING:
    from ..client import Client


class SearchMixin:
    async def search_messages(
        self: "Client",
        chat_id: int,
        query: str,
        limit: int = 30,
        marker: Any = None,
    ) -> MessageSearch:
        request: Dict[str, Any] = {"chatId": Int64(chat_id), "query": query, "count": limit}
        if marker is not None:
            request["marker"] = marker
        payload = await self._request(Opcode.SEARCH_IN_CHAT, request)
        return MessageSearch(
            results=[FoundMessage.parse(data, chat_id) for data in payload.get("result") or []],
            total=int(payload.get("total") or 0),
            marker=payload.get("marker"),
        )

    async def search_all_messages(self: "Client", query: str, limit: int = 30, marker: Any = None) -> MessageSearch:
        request: Dict[str, Any] = {"query": query, "count": limit}
        if marker is not None:
            request["marker"] = marker
        payload = await self._request(Opcode.SEARCH_MESSAGES, request)
        return MessageSearch(
            results=[FoundMessage.parse(data) for data in payload.get("result") or [] if isinstance(data, dict) and data.get("message")],
            total=int(payload.get("total") or 0),
            marker=payload.get("marker"),
        )

    async def search(self: "Client", query: str, limit: int = 40) -> GlobalSearch:
        payload = await self._request(Opcode.SEARCH, {"query": query, "count": limit, "type": "ALL"})
        result = GlobalSearch()
        for item in payload.get("result") or []:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("chat"), dict):
                result.chats.append(Chat.parse(item["chat"]))
            contact: Optional[Dict[str, Any]] = item.get("contact")
            if isinstance(contact, dict):
                result.users.append(User.parse(contact.get("contact", contact)))
        return result
