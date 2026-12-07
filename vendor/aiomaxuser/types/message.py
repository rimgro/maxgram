from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from ..enums import ElementType, MessageStatus
from ._utils import as_dict, as_int, as_list, as_optional_int, as_optional_str, as_str, to_datetime
from .attachments import Attachment
from .reactions import Reactions


@dataclass
class Element:
    type: ElementType
    start: int
    length: int
    url: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def end(self) -> int:
        return self.start + self.length

    @classmethod
    def parse(cls, data: Any) -> "Element":
        data = as_dict(data)
        attributes = as_dict(data.get("attributes"))
        return cls(
            type=ElementType(as_str(data.get("type"))),
            start=as_int(data.get("from")),
            length=as_int(data.get("length")),
            url=as_optional_str(attributes.get("url")),
            attributes=attributes,
        )

    def to_request(self) -> Dict[str, Any]:
        element: Dict[str, Any] = {"type": self.type.value}
        if self.type == ElementType.LINK:
            element["attributes"] = {"url": self.url or ""}
        element["from"] = self.start
        element["length"] = self.length
        return element


@dataclass
class MessageViews:
    views: int = 0
    forwards: int = 0

    @classmethod
    def parse(cls, data: Any) -> "MessageViews":
        data = as_dict(data)
        return cls(views=as_int(data.get("views")), forwards=as_int(data.get("forwards")))


@dataclass
class MessageLink:
    type: str
    message: Optional["Message"] = None
    chat_id: Optional[int] = None
    chat_name: Optional[str] = None

    @classmethod
    def parse(cls, data: Any, chat_id: int) -> "MessageLink":
        data = as_dict(data)
        source_chat_id = as_optional_int(data.get("chatId"))
        message_data = data.get("message")
        return cls(
            type=as_str(data.get("type")),
            message=Message.parse(message_data, source_chat_id or chat_id) if isinstance(message_data, dict) else None,
            chat_id=source_chat_id,
            chat_name=as_optional_str(data.get("chatName")),
        )


@dataclass
class Message:
    id: int
    chat_id: int
    sender_id: int = 0
    text: str = ""
    elements: List[Element] = field(default_factory=list)
    attachments: List[Attachment] = field(default_factory=list)
    time: int = 0
    update_time: Optional[int] = None
    status: MessageStatus = MessageStatus.NORMAL
    type: str = ""
    cid: Optional[int] = None
    link: Optional[MessageLink] = None
    reactions: Reactions = field(default_factory=Reactions)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def date(self) -> Optional[datetime]:
        return to_datetime(self.time)

    @property
    def edit_date(self) -> Optional[datetime]:
        return to_datetime(self.update_time)

    @property
    def is_edited(self) -> bool:
        return self.status == MessageStatus.EDITED

    @property
    def is_deleted(self) -> bool:
        return self.status == MessageStatus.REMOVED

    @property
    def html(self) -> str:
        from ..formatting import to_html

        return to_html(self.text, self.elements)

    @property
    def reply_to(self) -> Optional["Message"]:
        return self.link.message if self.link and self.link.type == "REPLY" else None

    @property
    def forwarded(self) -> Optional["Message"]:
        return self.link.message if self.link and self.link.type == "FORWARD" else None

    @classmethod
    def parse(cls, data: Any, chat_id: int) -> "Message":
        data = as_dict(data)
        link = data.get("link")
        return cls(
            id=as_int(data.get("id")),
            chat_id=chat_id,
            sender_id=as_int(data.get("sender")),
            text=as_str(data.get("text")),
            elements=[Element.parse(element) for element in as_list(data.get("elements"))],
            attachments=[Attachment.parse(attach) for attach in as_list(data.get("attaches"))],
            time=as_int(data.get("time")),
            update_time=as_optional_int(data.get("updateTime")),
            status=MessageStatus(as_str(data.get("status")) or MessageStatus.NORMAL.value),
            type=as_str(data.get("type")),
            cid=as_optional_int(data.get("cid")),
            link=MessageLink.parse(link, chat_id) if isinstance(link, dict) else None,
            reactions=Reactions.parse(data.get("reactionInfo")),
            raw=data,
        )
