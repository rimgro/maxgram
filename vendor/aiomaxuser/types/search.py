from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from ._utils import as_dict, as_int, as_list, as_str
from .chat import Chat
from .message import Message
from .user import User


@dataclass
class FoundMessage:
    message: Message
    highlights: List[str] = field(default_factory=list)

    @classmethod
    def parse(cls, data: Any, chat_id: Optional[int] = None) -> "FoundMessage":
        data = as_dict(data)
        return cls(
            message=Message.parse(data.get("message"), chat_id if chat_id is not None else as_int(data.get("chatId"))),
            highlights=[as_str(item) for item in as_list(data.get("highlights"))],
        )


@dataclass
class MessageSearch:
    results: List[FoundMessage] = field(default_factory=list)
    total: int = 0
    marker: Any = None

    @property
    def has_more(self) -> bool:
        return self.marker is not None


@dataclass
class GlobalSearch:
    chats: List[Chat] = field(default_factory=list)
    users: List[User] = field(default_factory=list)
