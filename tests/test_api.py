from __future__ import annotations

import asyncio

from aiohttp.test_utils import TestClient, TestServer

from maxgram.backends.base import Backend
from maxgram.backends.fake import FakeBackend
from maxgram.config import Config
from maxgram.daemon import create_app
from maxgram.events import EventBus

AUTH = {"Authorization": "Bearer test-key"}


def _config() -> Config:
    return Config(api_key="test-key", fake=True)


async def _json(response):
    return await response.json()


def test_auth_is_required_on_every_endpoint():
    async def scenario():
        app = create_app(_config(), FakeBackend())
        async with TestClient(TestServer(app)) as client:
            for path in ("/health", "/chats", "/chats/1/messages", "/events"):
                assert (await client.get(path)).status == 401, path
                assert (await client.get(path, headers={"X-API-Key": "wrong"})).status == 401, path
                assert (await client.get(path, headers={"X-API-Key": "test-key"})).status == 200, path
            assert (await client.get("/health", headers=AUTH)).status == 200

    asyncio.run(scenario())


def test_health_chats_messages_send_and_events():
    async def scenario():
        bus = EventBus()
        app = create_app(_config(), FakeBackend(), bus)
        async with TestClient(TestServer(app)) as client:
            health = await _json(await client.get("/health", headers=AUTH))
            assert health["ok"] is True
            assert health["connected"] is True
            assert health["me"]["name"] == "Fake User"
            assert health["backend"] == "fake"

            chats_response = await client.get("/chats", headers=AUTH)
            assert chats_response.status == 200
            chats = (await chats_response.json())["chats"]
            assert len(chats) == 4
            assert {"id", "title", "type", "unread", "last_message"} <= set(chats[0])
            chat_id = chats[0]["id"]

            history = await _json(await client.get(f"/chats/{chat_id}/messages?limit=2", headers=AUTH))
            assert history["chat_id"] == chat_id
            assert len(history["messages"]) == 2

            sent_response = await client.post(
                f"/chats/{chat_id}/messages", headers=AUTH, json={"text": "hello from test"}
            )
            assert sent_response.status == 201
            sent = (await sent_response.json())["message"]
            assert sent["text"] == "hello from test"

            history = await _json(await client.get(f"/chats/{chat_id}/messages?limit=200", headers=AUTH))
            assert history["messages"][-1]["text"] == "hello from test"

            events = await _json(await client.get("/events?since=0&timeout=0.05", headers=AUTH))
            assert "message_new" in [event["type"] for event in events["events"]]
            assert events["cursor"] == events["events"][-1]["cursor"]

            # Cursor at head: long poll returns empty without hanging.
            empty = await _json(
                await client.get(f"/events?since={events['cursor']}&timeout=0.05", headers=AUTH)
            )
            assert empty["events"] == []

    asyncio.run(scenario())


def test_validation_and_not_found():
    async def scenario():
        app = create_app(_config(), FakeBackend())
        async with TestClient(TestServer(app)) as client:
            assert (await client.get("/chats/999/messages", headers=AUTH)).status == 404
            assert (await client.post("/chats/999/messages", headers=AUTH, json={"text": "x"})).status == 404
            assert (await client.get("/chats/1/messages?limit=0", headers=AUTH)).status == 400
            assert (await client.get("/chats/1/messages?limit=abc", headers=AUTH)).status == 400
            assert (await client.post("/chats/1/messages", headers=AUTH, json={})).status == 400
            assert (await client.post("/chats/1/messages", headers=AUTH, json={"text": "   "})).status == 400
            assert (await client.post("/chats/1/messages", headers=AUTH, data="not json")).status == 400
            assert (await client.get("/events?since=abc", headers=AUTH)).status == 400
            assert (await client.get("/events?since=-1", headers=AUTH)).status == 400
            assert (await client.get("/events?timeout=abc", headers=AUTH)).status == 400

    asyncio.run(scenario())


class _BrokenBackend(Backend):
    name = "broken"

    async def start(self) -> None:
        raise RuntimeError("no MAX for you")

    async def list_chats(self):
        return []

    async def get_messages(self, chat_id, limit=30):
        return []

    async def send_message(self, chat_id, text):
        raise NotImplementedError


def test_backend_failure_keeps_api_up_for_diagnostics():
    async def scenario():
        app = create_app(_config(), _BrokenBackend())
        async with TestClient(TestServer(app)) as client:
            health = await _json(await client.get("/health", headers=AUTH))
            assert health["ok"] is True
            assert health["connected"] is False
            assert "no MAX for you" in health["error"]
            assert (await client.get("/chats", headers=AUTH)).status == 503

    asyncio.run(scenario())
