from __future__ import annotations

import asyncio

import pytest

from maxgram.backends.base import ChatNotFound
from maxgram.backends.fake import FakeBackend
from maxgram.config import Config
from maxgram.daemon import build_backend


def test_fake_backend_is_seeded_and_emits_events():
    async def scenario():
        backend = FakeBackend()
        events = []

        async def sink(event_type, data):
            events.append((event_type, data))

        backend.set_event_sink(sink)
        await backend.start()

        chats = await backend.list_chats()
        assert len(chats) == 4
        assert chats[0].last_message is not None

        sent = await backend.send_message(1, "hello fake")
        assert sent.text == "hello fake"
        assert (await backend.list_chats())[0].last_message.text == "hello fake"

        await backend.edit_message(1, sent.id, "hello edited")
        await backend.delete_message(1, sent.id)
        injected = await backend.inject_message(2, "incoming!", sender_name="Alice")

        assert [event_type for event_type, _ in events] == [
            "message_new",
            "message_edit",
            "message_delete",
            "message_new",
        ]
        assert events[-1][1]["message"]["id"] == injected.id

        history = await backend.get_messages(2, limit=1)
        assert history[-1].text == "incoming!"

        with pytest.raises(ChatNotFound):
            await backend.get_messages(999)

        await backend.stop()
        assert backend.connected is False

    asyncio.run(scenario())


def test_build_backend_selection(monkeypatch):
    monkeypatch.delenv("MAXGRAM_FAKE", raising=False)
    assert build_backend(Config(fake=True)).name == "fake"
    assert build_backend(Config(fake=False)).name == "aiomaxuser"
    assert build_backend(Config(fake=False), fake=True).name == "fake"

    monkeypatch.setenv("MAXGRAM_FAKE", "1")
    assert build_backend(Config(fake=False)).name == "fake"
