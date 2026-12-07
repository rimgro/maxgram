"""In-process event log with cursors, used by ``GET /events``.

The plugin long-polls this instead of keeping a WebSocket open, which keeps
the Android side dependency-free. Cursors are monotonic within one daemon
run; ``reset`` tells a client when the daemon restarted and its cursor is
from an older run.
"""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any, Deque, Dict, List, Optional


class EventBus:
    def __init__(self, capacity: int = 1000) -> None:
        self._events: Deque[Dict[str, Any]] = deque(maxlen=capacity)
        self._next_cursor = 1
        self._condition = asyncio.Condition()

    @property
    def head(self) -> int:
        return self._next_cursor - 1

    @property
    def oldest(self) -> Optional[int]:
        return self._events[0]["cursor"] if self._events else None

    async def publish(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        async with self._condition:
            event: Dict[str, Any] = {"cursor": self._next_cursor, "type": event_type}
            if data:
                event.update(data)
            self._next_cursor += 1
            self._events.append(event)
            self._condition.notify_all()
            return event

    async def wait(self, since: int = 0, timeout: float = 25.0) -> Dict[str, Any]:
        """Return buffered events after ``since`` or wait up to ``timeout``."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(0.0, timeout)
        async with self._condition:
            while True:
                head = self.head
                reset = since > head
                if reset:
                    return {"cursor": head, "events": [], "gap": False, "reset": True}

                events: List[Dict[str, Any]] = [event for event in self._events if event["cursor"] > since]
                if events:
                    oldest = self.oldest
                    gap = oldest is not None and since < oldest - 1
                    return {"cursor": head, "events": events, "gap": gap, "reset": False}

                remaining = deadline - loop.time()
                if remaining <= 0:
                    return {"cursor": head, "events": [], "gap": False, "reset": False}
                try:
                    await asyncio.wait_for(self._condition.wait(), remaining)
                except asyncio.TimeoutError:
                    return {"cursor": self.head, "events": [], "gap": False, "reset": False}
