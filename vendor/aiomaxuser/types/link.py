from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from ._utils import as_dict
from .chat import Chat
from .user import User


@dataclass
class ResolvedLink:
    chat: Optional[Chat] = None
    user: Optional[User] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def parse(cls, data: Any) -> "ResolvedLink":
        data = as_dict(data)
        chat = data.get("chat")
        user = as_dict(data.get("user"))
        contact = user.get("contact")
        return cls(
            chat=Chat.parse(chat) if isinstance(chat, dict) else None,
            user=User.parse(contact) if isinstance(contact, dict) else None,
            raw=data,
        )
