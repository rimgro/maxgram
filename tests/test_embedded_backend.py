"""Offline tests for the thread-embedded MAX backend.

A fake engine implementing the small aiomaxuser surface is injected, so these
tests never open a socket and never need a token.
"""

from __future__ import annotations

import asyncio
import sys
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugin"
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

from embedded_backend import EmbeddedBackend, EmbeddedError  # noqa: E402


class _Message:
    def __init__(self, id: int, chat_id: int, sender_id: int, text: str, time: int, status: str = "NORMAL"):
        self.id = id
        self.chat_id = chat_id
        self.sender_id = sender_id
        self.text = text
        self.time = time
        self.status = status


class _Chat:
    def __init__(self, id: int, title: str, unread: int = 0, last_message: _Message | None = None):
        self.id = id
        self.title = title
        self.type = "DIALOG"
        self.raw = {"unread": unread}
        self.last_message = last_message


class _Me:
    id = 1
    full_name = "Fake User"
    username = "fake"


class FakeEngine:
    """Minimal stand-in for aiomaxuser.Client."""

    def __init__(self, token: str, device_id: str) -> None:
        self.token = token
        self.device_id = device_id
        self.me = _Me()
        self.chats: Dict[int, _Chat] = {
            1: _Chat(1, "MAX Support", unread=2, last_message=_Message(101, 1, 900, "hi", 1_000)),
            2: _Chat(2, "Alice", last_message=_Message(201, 2, 4, "hello", 2_000)),
        }
        self.history: Dict[int, List[_Message]] = {
            1: [_Message(101, 1, 900, "hi", 1_000)],
            2: [_Message(201, 2, 4, "hello", 2_000)],
        }
        self.handlers: Dict[str, List[Any]] = defaultdict(list)
        self.started = False
        self.stopped = False
        self.open_chats: List[int] = []

    # aiomaxuser callback registration
    def on_message(self, handler):
        self.handlers["message"].append(handler)

    def on_message_edit(self, handler):
        self.handlers["edit"].append(handler)

    def on_message_delete(self, handler):
        self.handlers["delete"].append(handler)

    def on_connect(self, handler):
        self.handlers["connect"].append(handler)

    def on_disconnect(self, handler):
        self.handlers["disconnect"].append(handler)

    async def _emit(self, kind: str, payload: Any) -> None:
        for handler in list(self.handlers[kind]):
            result = handler(payload)
            if asyncio.iscoroutine(result):
                await result

    async def start(self) -> None:
        self.started = True
        for handler in list(self.handlers["connect"]):
            result = handler()
            if asyncio.iscoroutine(result):
                await result

    async def stop(self) -> None:
        self.stopped = True

    async def open_chat(self, chat_id: int) -> None:
        self.open_chats.append(int(chat_id))

    async def get_history(self, chat_id: int, limit: int = 30) -> List[_Message]:
        return list(self.history.get(int(chat_id), []))[-limit:]

    async def send_message(self, chat_id: int, text: str) -> _Message:
        chat_id = int(chat_id)
        message = _Message(9_000 + len(self.history.get(chat_id, [])), chat_id, 1, text, 3_000)
        self.history.setdefault(chat_id, []).append(message)
        self.chats[chat_id].last_message = message
        await self._emit("message", message)
        return message

    async def emit_message(self, message: _Message) -> None:
        await self._emit("message", message)

    async def emit_edit(self, message: _Message) -> None:
        await self._emit("edit", message)

    async def emit_delete(self, message: _Message) -> None:
        await self._emit("delete", message)


def _engine_factory(token: str, device_id: str) -> FakeEngine:
    return FakeEngine(token, device_id)


@pytest.fixture
def backend():
    instance = EmbeddedBackend("token", "device", client_factory=_engine_factory)
    instance.start()
    assert instance.wait_ready(5)
    try:
        yield instance
    finally:
        instance.stop()


def test_start_status_chats_messages_and_send(backend):
    status = backend.status()
    assert status["state"] == "connected"
    assert status["connected"] is True
    assert status["me"]["name"] == "Fake User"

    chats = backend.chats()
    assert [chat["id"] for chat in chats] == [2, 1]
    assert chats[0]["title"] == "Alice"
    assert chats[1]["unread"] == 2

    messages = backend.messages(1, limit=10)
    assert messages[0]["text"] == "hi"
    assert backend._client.open_chats == [1]

    sent = backend.send(2, "hello from embedded")
    assert sent["text"] == "hello from embedded"
    assert sent["sender_name"] == "You"
    assert sent["status"] == "normal"
    assert backend.messages(2, 10)[-1]["text"] == "hello from embedded"

    event = backend.events.get_nowait()
    assert event["type"] == "message_new"
    assert event["message"]["text"] == "hello from embedded"
    assert event["chat"]["title"] == "Alice"


def _emit(backend: EmbeddedBackend, coro) -> None:
    asyncio.run_coroutine_threadsafe(coro, backend.loop).result(5)


def test_new_edit_delete_events_are_queued(backend):
    backend.drain_events()
    engine: FakeEngine = backend._client

    new = _Message(301, 2, 4, "incoming", 4_000)
    edited = _Message(202, 2, 4, "edited text", 4_100, status="EDITED")
    removed = _Message(203, 2, 4, "gone", 4_200, status="REMOVED")

    _emit(backend, engine.emit_message(new))
    _emit(backend, engine.emit_edit(edited))
    _emit(backend, engine.emit_delete(removed))

    events = backend.drain_events()
    assert [event["type"] for event in events] == ["message_new", "message_edit", "message_delete"]
    assert [event["message"]["status"] for event in events] == ["normal", "edited", "removed"]
    assert all(event["chat"]["id"] == 2 for event in events)


def test_stop_is_clean_and_idempotent():
    instance = EmbeddedBackend("token", "device", client_factory=_engine_factory)
    instance.start()
    assert instance.wait_ready(5)

    assert instance.stop(5) is True
    assert instance.running is False
    assert instance.status()["state"] == "stopped"
    assert instance._client is None
    assert instance.stop(5) is True

    with pytest.raises(EmbeddedError):
        instance.chats()


def test_missing_credentials_fail_without_starting_thread():
    instance = EmbeddedBackend("", "")
    instance.start()

    assert instance.running is False
    assert instance.wait_ready(1)
    status = instance.status()
    assert status["state"] == "error"
    assert "token" in status["error"].lower()


def test_connect_failure_is_reported_through_status():
    def broken_factory(token: str, device_id: str):
        raise RuntimeError("bad token")

    instance = EmbeddedBackend("token", "device", client_factory=broken_factory)
    instance.start()
    assert instance.wait_ready(5)
    status = instance.status()
    assert status["state"] == "error"
    assert "bad token" in status["error"]


def test_event_queue_survives_many_messages_and_is_thread_safe():
    instance = EmbeddedBackend("token", "device", client_factory=_engine_factory)
    instance.start()
    assert instance.wait_ready(5)
    try:
        engine: FakeEngine = instance._client
        errors: List[BaseException] = []

        def produce(offset: int) -> None:
            try:
                for index in range(10):
                    message = _Message(10_000 + offset * 10 + index, 1, 5, f"m{offset}-{index}", index)
                    asyncio.run_coroutine_threadsafe(engine.emit_message(message), instance.loop).result(5)
            except BaseException as error:  # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=produce, args=(index,)) for index in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)

        assert not errors
        events = instance.drain_events()
        assert len(events) == 30
        assert len({event["message"]["id"] for event in events}) == 30
    finally:
        instance.stop(5)
