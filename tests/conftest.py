from __future__ import annotations

import asyncio
import threading
from typing import Optional

import pytest

from maxgram.config import Config
from maxgram.daemon import start_daemon


class DaemonThread:
    """Run the real aiohttp daemon on an ephemeral port in a background thread."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.handle = None
        self.error: Optional[BaseException] = None
        self.thread = threading.Thread(target=self._run, name="maxgramd-test", daemon=True)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self.handle = self.loop.run_until_complete(
                start_daemon(self.config, host="127.0.0.1", port=0)
            )
        except BaseException as error:  # noqa: BLE001 - surfaced in start()
            self.error = error
            self.ready.set()
            return
        self.ready.set()
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()

    def start(self) -> "DaemonThread":
        self.thread.start()
        if not self.ready.wait(10):
            raise RuntimeError("daemon did not start in time")
        if self.error is not None:
            raise self.error
        return self

    @property
    def url(self) -> str:
        assert self.handle is not None
        return self.handle.url

    def stop(self) -> None:
        if self.handle is not None:
            future = asyncio.run_coroutine_threadsafe(self.handle.stop(), self.loop)
            future.result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)


@pytest.fixture
def daemon_server():
    server = DaemonThread(Config(api_key="test-key", fake=True, host="127.0.0.1", port=0)).start()
    try:
        yield server
    finally:
        server.stop()
