from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from ._utils import as_dict, as_optional_int
from .presence import Presence
from .user import User


@dataclass
class ChatMember:
    user: User
    presence: Optional[Presence] = None
    read_mark: Optional[int] = None

    @classmethod
    def parse(cls, data: Any) -> "ChatMember":
        data = as_dict(data)
        user = User.parse(data.get("contact"))
        presence = data.get("presence")
        return cls(
            user=user,
            presence=Presence.parse(user.id, presence) if isinstance(presence, dict) else None,
            read_mark=as_optional_int(data.get("readMark")),
        )
