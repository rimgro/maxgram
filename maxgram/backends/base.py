"""Backend contract shared by the fake and aiomaxuser engines.

The daemon never talks to MAX directly: it talks to a ``Backend``. That keeps
the fragile native protocol in one replaceable adapter and lets the whole
HTTP/CLI/plugin stack run against the fake backend without an account.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

EventSink = Callable[[str, Dict[str, Any]], Awaitable[None]]


class BackendError(RuntimeError):
    """Generic backend failure."""


class BackendNotConnected(BackendError):
    """The backend cannot serve requests right now."""


class ChatNotFound(BackendError):
    """Unknown chat id."""


@dataclass
class Message:
    id: int
    chat_id: int
    sender_id: int
    sender_name: str
    text: str
    time: int  # milliseconds since epoch
    status: str = "normal"  # normal | edited | removed

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Chat:
    id: int
    title: str
    type: str = "DIALOG"
    unread: int = 0
    last_message: Optional[Message] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["last_message"] = self.last_message.to_dict() if self.last_message else None
        return data


class Backend(ABC):
    """Minimal chat/text surface needed by maxgramd v1."""

    name = "base"

    def __init__(self) -> None:
        self._event_sink: Optional[EventSink] = None
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    def set_event_sink(self, sink: Optional[EventSink]) -> None:
        self._event_sink = sink

    async def _emit(self, event_type: str, data: Dict[str, Any]) -> None:
        if self._event_sink is not None:
            await self._event_sink(event_type, data)

    async def start(self) -> None:
        self._connected = True

    async def stop(self) -> None:
        self._connected = False

    async def me(self) -> Optional[Dict[str, Any]]:
        return None

    @abstractmethod
    async def list_chats(self) -> List[Chat]:
        raise NotImplementedError

    @abstractmethod
    async def get_messages(self, chat_id: int, limit: int = 30) -> List[Message]:
        raise NotImplementedError

    @abstractmethod
    async def send_message(self, chat_id: int, text: str) -> Message:
        raise NotImplementedError
