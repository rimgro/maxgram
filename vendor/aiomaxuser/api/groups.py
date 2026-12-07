from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional

from ..enums import ChatType, Opcode
from ..transport import Int64
from ..types import Chat, ChatMember

if TYPE_CHECKING:
    from ..client import Client
    from .media import FileInput


class GroupsMixin:
    async def _send_control(self: "Client", chat_id: Optional[int], control: Dict[str, Any]) -> Dict[str, Any]:
        request: Dict[str, Any] = {}
        if chat_id is not None:
            request["chatId"] = Int64(chat_id)
        request["message"] = {"cid": Int64(self._next_cid()), "attaches": [{"_type": "CONTROL", **control}]}
        request["notify"] = True
        return await self._request(Opcode.SEND_MESSAGE, request)

    async def _create_chat(self: "Client", chat_type: ChatType, title: str, user_ids: Iterable[int]) -> Chat:
        payload = await self._send_control(
            None,
            {"event": "new", "chatType": chat_type.value, "title": title, "userIds": [Int64(user_id) for user_id in user_ids]},
        )
        return self._chat_from_response(payload)

    async def create_group(self: "Client", title: str, user_ids: Iterable[int] = ()) -> Chat:
        return await self._create_chat(ChatType.CHAT, title, user_ids)

    async def create_channel(self: "Client", title: str) -> Chat:
        return await self._create_chat(ChatType.CHANNEL, title, ())

    async def set_chat_title(self: "Client", chat_id: int, title: str) -> Chat:
        payload = await self._send_control(chat_id, {"event": "title", "title": title})
        return self._chat_from_response(payload)

    async def set_chat_photo(self: "Client", chat_id: int, photo: "FileInput") -> Chat:
        uploaded = await self.upload_photo(photo)
        payload = await self._request(Opcode.UPDATE_CHAT, {"chatId": Int64(chat_id), "photoToken": uploaded.token})
        return self._chat_from_response(payload)

    async def get_members(self: "Client", chat_id: int, limit: int = 50, marker: Any = None) -> List[ChatMember]:
        request: Dict[str, Any] = {"chatId": Int64(chat_id), "type": "MEMBER", "count": limit}
        if marker is not None:
            request["marker"] = marker
        payload = await self._request(Opcode.GET_MEMBERS, request)
        return [ChatMember.parse(data) for data in payload.get("members") or []]

    async def add_members(self: "Client", chat_id: int, user_ids: Iterable[int], show_history: bool = True) -> Chat:
        payload = await self._request(
            Opcode.UPDATE_MEMBERS,
            {
                "chatId": Int64(chat_id),
                "userIds": [Int64(user_id) for user_id in user_ids],
                "showHistory": show_history,
                "operation": "add",
            },
        )
        return self._chat_from_response(payload)

    async def remove_members(
        self: "Client",
        chat_id: int,
        user_ids: Iterable[int],
        delete_messages: bool = False,
    ) -> Chat:
        payload = await self._request(
            Opcode.UPDATE_MEMBERS,
            {
                "chatId": Int64(chat_id),
                "userIds": [Int64(user_id) for user_id in user_ids],
                "operation": "remove",
                "cleanMsgPeriod": -1 if delete_messages else 0,
            },
        )
        return self._chat_from_response(payload)

    async def leave_chat(self: "Client", chat_id: int) -> None:
        await self._request(Opcode.LEAVE_CHAT, {"chatId": Int64(chat_id)})
        self.chats.pop(chat_id, None)

    async def delete_chat(self: "Client", chat_id: int, for_everyone: bool = False) -> None:
        await self._request(
            Opcode.DELETE_CHAT,
            {"chatId": Int64(chat_id), "lastEventTime": self.server_time, "forAll": for_everyone},
        )
        self.chats.pop(chat_id, None)

    async def clear_history(self: "Client", chat_id: int, for_everyone: bool = False) -> None:
        await self._request(
            Opcode.CLEAR_HISTORY,
            {"chatId": Int64(chat_id), "forAll": for_everyone, "lastEventTime": self.server_time},
        )
