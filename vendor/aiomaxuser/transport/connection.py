from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable, Dict, Optional

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from ..config import Config
from ..enums import Opcode
from ..errors import ConnectionClosedError, RequestTimeoutError, ServerError
from .protocol import CMD_ERROR, CMD_REQUEST, CMD_RESPONSE, MAX_SEQ, Frame, Int64, decode_frame, encode_frame

WEBSOCKET_URL = "wss://api.oneme.ru/websocket"
ORIGIN = "https://web.max.ru"
PROTOCOL_ERROR_PREFIX = "proto."

logger = logging.getLogger("aiomaxuser.transport")

EventHandler = Callable[[Frame], Awaitable[None]]
CloseHandler = Callable[[str], Awaitable[None]]


def _redact(value: Any, key: str = "") -> Any:
    if key.lower() == "token":
        return "<hidden>"
    if isinstance(value, dict):
        return {k: _redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item, key) for item in value]
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return value


class Connection:
    def __init__(self, config: Config, on_event: EventHandler, on_close: CloseHandler) -> None:
        self._config = config
        self._on_event = on_event
        self._on_close = on_close
        self._websocket: Optional[ClientConnection] = None
        self._seq = 0
        self._last_incoming_seq = 0
        self._futures: Dict[int, asyncio.Future[Frame]] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._last_received = 0.0
        self._active_until = 0.0
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._websocket is not None and not self._closing

    @property
    def interactive(self) -> bool:
        return not self._config.ghost_mode or time.monotonic() < self._active_until

    def _headers(self) -> Dict[str, str]:
        user_agent = self._config.user_agent
        headers = {
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Accept-Encoding": "gzip, deflate, br, zstd",
        }
        if user_agent.accept_language:
            headers["Accept-Language"] = user_agent.accept_language
        return headers

    async def connect(self) -> None:
        self._closing = False
        self._seq = 0
        self._last_incoming_seq = 0
        self._websocket = await connect(
            WEBSOCKET_URL,
            origin=ORIGIN,
            user_agent_header=self._config.user_agent.user_agent,
            additional_headers=self._headers(),
            compression="deflate",
            proxy=self._config.proxy,
            open_timeout=self._config.request_timeout,
            ping_interval=None,
            max_size=None,
        )
        self._last_received = time.monotonic()
        self._tasks = [asyncio.create_task(self._receive_loop()), asyncio.create_task(self._ping_loop())]
        logger.info("Connected to %s", WEBSOCKET_URL)

    async def close(self, reason: str = "closed by client") -> None:
        if self._closing:
            return
        self._closing = True
        current = asyncio.current_task()
        for task in self._tasks:
            if task is not current:
                task.cancel()
        self._tasks = []
        for future in self._futures.values():
            if not future.done():
                future.set_exception(ConnectionClosedError(reason))
        self._futures.clear()
        if self._websocket is not None:
            await self._websocket.close()
            self._websocket = None

    def show_online(self, duration: float) -> bool:
        was_interactive = self.interactive
        self._active_until = time.monotonic() + duration
        return not was_interactive

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    async def _write(self, frame: Frame) -> None:
        if self._websocket is None or self._closing:
            raise ConnectionClosedError("not connected")
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("↑ cmd=%d seq=%d opcode=%d %s", frame.cmd, frame.seq, frame.opcode, _redact(frame.payload))
        try:
            await self._websocket.send(encode_frame(frame))
        except ConnectionClosed as error:
            raise ConnectionClosedError(str(error)) from error
        if frame.cmd == CMD_REQUEST and frame.seq >= MAX_SEQ:
            logger.info("Request sequence limit reached, reopening the connection")
            asyncio.create_task(self._fail("sequence limit reached"))

    async def send(self, opcode: Opcode, payload: Any = None) -> None:
        await self._write(Frame(CMD_REQUEST, self._next_seq(), int(opcode), payload))

    async def request(self, opcode: Opcode, payload: Any = None, timeout: Optional[float] = None) -> Any:
        frame = Frame(CMD_REQUEST, self._next_seq(), int(opcode), payload)
        future: asyncio.Future[Frame] = asyncio.get_running_loop().create_future()
        self._futures[frame.seq] = future
        try:
            await self._write(frame)
            response = await asyncio.wait_for(future, timeout or self._config.request_timeout)
        except asyncio.TimeoutError as error:
            raise RequestTimeoutError(f"no response to opcode {int(opcode)}") from error
        finally:
            self._futures.pop(frame.seq, None)
        if response.cmd == CMD_ERROR:
            error = ServerError.from_payload(response.payload)
            if error.code.startswith(PROTOCOL_ERROR_PREFIX):
                asyncio.create_task(self._fail(f"protocol error {error.code}"))
            raise error
        return response.payload

    async def ping(self) -> None:
        await self.send(Opcode.PING, {"interactive": self.interactive})

    async def _acknowledge(self, frame: Frame) -> None:
        if frame.opcode == Opcode.PING:
            payload = None
        elif frame.opcode == Opcode.ON_MESSAGE and isinstance(frame.payload, dict):
            message = frame.payload.get("message") or {}
            payload = {"chatId": Int64(frame.payload.get("chatId", 0)), "messageId": Int64(message.get("id", 0))}
        else:
            return
        await self._write(Frame(CMD_RESPONSE, frame.seq, frame.opcode, payload))

    async def _receive_loop(self) -> None:
        reason = "connection closed"
        try:
            async for data in self._websocket:
                if not isinstance(data, bytes):
                    continue
                try:
                    frame = decode_frame(data)
                except Exception as error:
                    logger.warning("Failed to decode a frame: %s", error)
                    continue
                self._last_received = time.monotonic()
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("↓ cmd=%d seq=%d opcode=%d %s", frame.cmd, frame.seq, frame.opcode, _redact(frame.payload))

                if frame.cmd in (CMD_RESPONSE, CMD_ERROR):
                    future = self._futures.get(frame.seq)
                    if future is not None and not future.done():
                        future.set_result(frame)
                    continue

                if frame.seq <= self._last_incoming_seq and frame.seq != 0:
                    continue
                self._last_incoming_seq = frame.seq
                await self._acknowledge(frame)
                asyncio.create_task(self._dispatch(frame))
        except ConnectionClosed as error:
            reason = f"connection closed: {error}"
        except asyncio.CancelledError:
            return
        except Exception as error:
            reason = f"receive error: {error}"
        await self._fail(reason)

    async def _dispatch(self, frame: Frame) -> None:
        try:
            await self._on_event(frame)
        except Exception:
            logger.exception("Event handler failed for opcode %d", frame.opcode)

    async def _ping_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._config.ping_interval)
                if time.monotonic() - self._last_received > self._config.ping_timeout:
                    await self._fail("ping timeout")
                    return
                await self.ping()
        except asyncio.CancelledError:
            return
        except ConnectionClosedError as error:
            await self._fail(str(error))

    async def _fail(self, reason: str) -> None:
        if self._closing:
            return
        logger.warning("Connection lost: %s", reason)
        await self.close(reason)
        await self._on_close(reason)
