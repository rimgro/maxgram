"""In-memory MAX backend used for demos and tests.

Seeded with a few chats and messages, emits the same events as the real
backend, and never touches the network. ``MAXGRAM_FAKE=1`` or ``--fake``
selects it.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

from .base import Backend, Chat, ChatNotFound, Message

_SEED_TIME = 1_763_000_000_000  # fixed base so demos/tests are reproducible


class FakeBackend(Backend):
    name = "fake"

    def __init__(self) -> None:
        super().__init__()
        self._chats: Dict[int, Chat] = {}
        self._messages: Dict[int, List[Message]] = {}
        self._next_message_id = 10_000
        self._seed()

    # ------------------------------------------------------------------ seed
    def _seed(self) -> None:
        self._chats = {
            1: Chat(id=1, title="MAX Support", type="DIALOG", unread=2),
            2: Chat(id=2, title="Weekend plans", type="CHAT", unread=0),
            3: Chat(id=3, title="MAX News", type="CHANNEL", unread=1),
            4: Chat(id=4, title="Alice", type="DIALOG", unread=0),
        }
        self._messages = {
            1: [
                Message(101, 1, 900, "MAX Support", "Hi! How can we help?", _SEED_TIME - 600_000),
                Message(102, 1, 900, "MAX Support", "This is the official support bot.", _SEED_TIME - 540_000),
                Message(103, 1, 1, "You", "Testing the bridge.", _SEED_TIME - 480_000),
            ],
            2: [
                Message(201, 2, 2, "Alice", "Cinema on Saturday?", _SEED_TIME - 3_600_000),
                Message(202, 2, 3, "Bob", "I'm in, 19:00 works", _SEED_TIME - 3_540_000),
                Message(203, 2, 1, "You", "Booked two tickets.", _SEED_TIME - 3_480_000),
            ],
            3: [
                Message(301, 3, 700, "MAX News", "MAX 26.12 is out with new features.", _SEED_TIME - 7_200_000),
            ],
            4: [
                Message(401, 4, 4, "Alice", "Sent you the files on MAX.", _SEED_TIME - 900_000),
            ],
        }
        for chat_id, messages in self._messages.items():
            if messages:
                self._chats[chat_id].last_message = messages[-1]

    # --------------------------------------------------------------- helpers
    def _chat(self, chat_id: int) -> Chat:
        chat = self._chats.get(int(chat_id))
        if chat is None:
            raise ChatNotFound(f"chat {chat_id} not found")
        return chat

    def _store(self, message: Message) -> Message:
        self._messages.setdefault(message.chat_id, []).append(message)
        self._chats[message.chat_id].last_message = message
        return message

    # --------------------------------------------------------------- backend
    async def me(self) -> Optional[Dict[str, object]]:
        return {"id": 1, "name": "Fake User", "username": "fake"}

    async def list_chats(self) -> List[Chat]:
        chats = list(self._chats.values())
        chats.sort(key=lambda chat: (chat.last_message.time if chat.last_message else 0), reverse=True)
        return chats

    async def get_messages(self, chat_id: int, limit: int = 30) -> List[Message]:
        self._chat(chat_id)
        messages = self._messages.get(int(chat_id), [])
        return list(messages[-max(1, limit):])

    async def send_message(self, chat_id: int, text: str) -> Message:
        chat = self._chat(chat_id)
        self._next_message_id += 1
        message = Message(
            id=self._next_message_id,
            chat_id=chat.id,
            sender_id=1,
            sender_name="You",
            text=text,
            time=int(time.time() * 1000),
        )
        self._store(message)
        await self._emit("message_new", {"chat": chat.to_dict(), "message": message.to_dict()})
        return message

    # ---------------------------------------------- test/demo-only mutations
    async def inject_message(
        self,
        chat_id: int,
        text: str,
        sender_id: int = 2,
        sender_name: str = "Alice",
    ) -> Message:
        chat = self._chat(chat_id)
        self._next_message_id += 1
        message = Message(
            id=self._next_message_id,
            chat_id=chat.id,
            sender_id=sender_id,
            sender_name=sender_name,
            text=text,
            time=int(time.time() * 1000),
        )
        self._store(message)
        chat.unread += 1
        await self._emit("message_new", {"chat": chat.to_dict(), "message": message.to_dict()})
        return message

    async def edit_message(self, chat_id: int, message_id: int, text: str) -> Message:
        chat = self._chat(chat_id)
        message = self._find(chat.id, message_id)
        message.text = text
        message.status = "edited"
        await self._emit("message_edit", {"chat": chat.to_dict(), "message": message.to_dict()})
        return message

    async def delete_message(self, chat_id: int, message_id: int) -> Message:
        chat = self._chat(chat_id)
        message = self._find(chat.id, message_id)
        message.status = "removed"
        await self._emit("message_delete", {"chat": chat.to_dict(), "message": message.to_dict()})
        return message

    def _find(self, chat_id: int, message_id: int) -> Message:
        for message in self._messages.get(chat_id, []):
            if message.id == message_id:
                return message
        raise ChatNotFound(f"message {message_id} not found in chat {chat_id}")
