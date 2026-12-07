from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Union

from ..enums import Opcode
from ..transport import Int64
from ..types import Presence, Profile, User

if TYPE_CHECKING:
    from ..client import Client


class ContactsMixin:
    async def get_users(self: "Client", user_ids: Iterable[int]) -> List[User]:
        payload = await self._request(Opcode.GET_CONTACTS, {"contactIds": [Int64(user_id) for user_id in user_ids]})
        return [User.parse(data) for data in payload.get("contacts") or []]

    async def get_user(self: "Client", user_id: int) -> Optional[User]:
        users = await self.get_users([user_id])
        return users[0] if users else None

    async def get_presence(self: "Client", user_ids: Iterable[int]) -> Dict[int, Presence]:
        payload = await self._request(Opcode.GET_PRESENCE, {"contactIds": [Int64(user_id) for user_id in user_ids]})
        presence = payload.get("presence")
        if not isinstance(presence, dict):
            return {}
        return {int(user_id): Presence.parse(int(user_id), data) for user_id, data in presence.items()}

    async def find_user_by_phone(self: "Client", phone: Union[str, int]) -> Optional[User]:
        payload = await self._request(Opcode.FIND_BY_PHONE, {"phone": str(phone)})
        contact = payload.get("contact")
        return User.parse(contact) if isinstance(contact, dict) else None

    async def _update_contact(self: "Client", user_id: int, action: str, **fields: Any) -> Dict[str, Any]:
        return await self._request(Opcode.UPDATE_CONTACT, {"contactId": Int64(user_id), "action": action, **fields})

    async def add_contact(self: "Client", user_id: int) -> User:
        payload = await self._update_contact(user_id, "ADD")
        return User.parse(payload.get("contact"))

    async def rename_contact(self: "Client", user_id: int, first_name: str, last_name: str = "") -> User:
        fields: Dict[str, Any] = {"firstName": first_name}
        if last_name:
            fields["lastName"] = last_name
        payload = await self._update_contact(user_id, "UPDATE", **fields)
        return User.parse(payload.get("contact"))

    async def remove_contact(self: "Client", user_id: int) -> None:
        await self._update_contact(user_id, "REMOVE")

    async def block_user(self: "Client", user_id: int) -> None:
        await self._update_contact(user_id, "BLOCK")

    async def unblock_user(self: "Client", user_id: int) -> None:
        await self._update_contact(user_id, "UNBLOCK")

    async def update_profile(
        self: "Client",
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Profile:
        me = self.me
        request: Dict[str, Any] = {
            "firstName": first_name if first_name is not None else (me.first_name if me else ""),
            "lastName": (last_name if last_name is not None else (me.last_name if me else "")) or None,
            "description": description if description is not None else (me.description if me else None),
        }
        payload = await self._request(Opcode.UPDATE_PROFILE, request)
        self.me = Profile.parse(payload.get("profile"))
        return self.me
