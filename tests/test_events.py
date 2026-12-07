from __future__ import annotations

import asyncio

from maxgram.events import EventBus


def test_cursor_is_monotonic_and_filters_since():
    async def scenario():
        bus = EventBus()
        first = await bus.publish("status", {"connected": True})
        second = await bus.publish("message_new", {"message": {"id": 1}})
        assert second["cursor"] == first["cursor"] + 1

        result = await bus.wait(since=first["cursor"], timeout=0.01)
        assert [event["type"] for event in result["events"]] == ["message_new"]
        assert result["cursor"] == second["cursor"]

    asyncio.run(scenario())


def test_long_poll_wakes_up_on_publish():
    async def scenario():
        bus = EventBus()
        waiter = asyncio.create_task(bus.wait(since=0, timeout=2))
        await asyncio.sleep(0.05)
        await bus.publish("status", {"connected": True})
        result = await asyncio.wait_for(waiter, 1)
        assert len(result["events"]) == 1
        assert result["events"][0]["connected"] is True

    asyncio.run(scenario())


def test_timeout_returns_empty():
    async def scenario():
        bus = EventBus()
        loop = asyncio.get_running_loop()
        started = loop.time()
        result = await bus.wait(since=0, timeout=0.05)
        assert result["events"] == []
        assert loop.time() - started < 1

    asyncio.run(scenario())


def test_reset_when_client_cursor_is_ahead():
    async def scenario():
        bus = EventBus()
        await bus.publish("status", {"connected": True})
        result = await bus.wait(since=999, timeout=0.01)
        assert result["reset"] is True
        assert result["cursor"] == 1

    asyncio.run(scenario())


def test_gap_when_buffer_dropped_events():
    async def scenario():
        bus = EventBus(capacity=2)
        for index in range(4):
            await bus.publish("status", {"n": index})
        result = await bus.wait(since=0, timeout=0.01)
        assert result["gap"] is True
        assert [event["n"] for event in result["events"]] == [2, 3]

    asyncio.run(scenario())
