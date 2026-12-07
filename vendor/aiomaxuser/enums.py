from __future__ import annotations

from enum import Enum, IntEnum


class Opcode(IntEnum):
    PING = 1
    INIT = 6
    UPDATE_PROFILE = 16
    AUTH = 19
    UPDATE_SETTINGS = 22
    GET_CONTACTS = 32
    UPDATE_CONTACT = 34
    GET_PRESENCE = 35
    FIND_BY_PHONE = 46
    GET_CHATS = 48
    GET_MESSAGES = 49
    CHAT_MARK = 50
    DELETE_CHAT = 52
    CLEAR_HISTORY = 54
    UPDATE_CHAT = 55
    LEAVE_CHAT = 58
    GET_MEMBERS = 59
    SEARCH = 60
    SEND_MESSAGE = 64
    TYPING = 65
    DELETE_MESSAGE = 66
    EDIT_MESSAGE = 67
    SEARCH_MESSAGES = 68
    GET_MESSAGES_BY_ID = 71
    SEARCH_IN_CHAT = 73
    GET_MESSAGE_STATS = 74
    SUBSCRIBE_CHAT = 75
    UPDATE_MEMBERS = 77
    PHOTO_UPLOAD = 80
    VIDEO_UPLOAD = 82
    GET_VIDEO = 83
    FILE_UPLOAD = 87
    GET_FILE = 88
    RESOLVE_LINK = 89
    ON_MESSAGE = 128
    ON_PRESENCE = 132
    ON_ATTACH_READY = 136
    ADD_REACTION = 178
    REMOVE_REACTION = 179
    GET_REACTIONS = 180
    GET_REACTION_USERS = 181


class ChatType(str, Enum):
    DIALOG = "DIALOG"
    CHAT = "CHAT"
    CHANNEL = "CHANNEL"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def _missing_(cls, value: object) -> "ChatType":
        return cls.UNKNOWN


class MessageStatus(str, Enum):
    NORMAL = "NORMAL"
    EDITED = "EDITED"
    REMOVED = "REMOVED"

    @classmethod
    def _missing_(cls, value: object) -> "MessageStatus":
        return cls.NORMAL


class AttachmentType(str, Enum):
    PHOTO = "PHOTO"
    VIDEO = "VIDEO"
    FILE = "FILE"
    AUDIO = "AUDIO"
    STICKER = "STICKER"
    CONTROL = "CONTROL"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def _missing_(cls, value: object) -> "AttachmentType":
        return cls.UNKNOWN


class ElementType(str, Enum):
    STRONG = "STRONG"
    EMPHASIZED = "EMPHASIZED"
    UNDERLINE = "UNDERLINE"
    STRIKETHROUGH = "STRIKETHROUGH"
    MONOSPACED = "MONOSPACED"
    CODE = "CODE"
    QUOTE = "QUOTE"
    HEADING = "HEADING"
    LINK = "LINK"
    USER_MENTION = "USER_MENTION"
    ANIMOJI = "ANIMOJI"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def _missing_(cls, value: object) -> "ElementType":
        return cls.UNKNOWN


class TypingAction(str, Enum):
    TEXT = "TEXT"
    PHOTO = "PHOTO"
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
    FILE = "FILE"
    STICKER = "STICKER"
    VIDEO_MESSAGE = "VIDEO_MSG"


class PresenceStatus(IntEnum):
    OFFLINE = 0
    ONLINE = 1
