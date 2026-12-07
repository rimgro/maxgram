from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Iterable, List

from ..enums import Opcode
from ..transport import Int64
from ..types import ReactionUser, Reactions

if TYPE_CHECKING:
    from ..client import Client


class ReactionsMixin:
    async def add_reaction(self: "Client", chat_id: int, message_id: int, reaction: str) -> Reactions:
        payload = await self._request(
            Opcode.ADD_REACTION,
            {"chatId": Int64(chat_id), "messageId": Int64(message_id), "reaction": {"reactionType": "EMOJI", "id": reaction}},
        )
        return Reactions.parse(payload.get("reactionInfo"))

    async def remove_reaction(self: "Client", chat_id: int, message_id: int) -> Reactions:
        payload = await self._request(Opcode.REMOVE_REACTION, {"chatId": Int64(chat_id), "messageId": Int64(message_id)})
        return Reactions.parse(payload.get("reactionInfo"))

    async def get_reactions(self: "Client", chat_id: int, message_ids: Iterable[int]) -> Dict[int, Reactions]:
        payload = await self._request(
            Opcode.GET_REACTIONS,
            {"chatId": Int64(chat_id), "messageIds": [Int64(message_id) for message_id in message_ids]},
        )
        reactions = payload.get("messagesReactions")
        if not isinstance(reactions, dict):
            return {}
        return {int(message_id): Reactions.parse(data) for message_id, data in reactions.items()}

    async def get_reaction_users(self: "Client", chat_id: int, message_id: int, limit: int = 100) -> List[ReactionUser]:
        payload = await self._request(
            Opcode.GET_REACTION_USERS,
            {"chatId": Int64(chat_id), "messageId": Int64(message_id), "count": limit},
        )
        return [ReactionUser.parse(data) for data in payload.get("reactions") or []]
