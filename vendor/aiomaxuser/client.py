from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, TypeVar

from .api import ChatsMixin, ContactsMixin, GroupsMixin, MediaMixin, MessagesMixin, ReactionsMixin, SearchMixin
from .config import Config
from .enums import MessageStatus, Opcode
from .errors import SessionExpiredError
from .transport import Connection, Frame, Int64
from .types import Chat, Message, Presence, Profile
from .versions import update_app_version

logger = logging.getLogger("aiomaxuser")

Handler = TypeVar("Handler", bound=Callable[..., Any])


class Client(ChatsMixin, GroupsMixin, ContactsMixin, MessagesMixin, ReactionsMixin, SearchMixin, MediaMixin):
    def __init__(self, config: Config) -> None:
        self.config = config
        self.me: Optional[Profile] = None
        self.chats: Dict[int, Chat] = {}
        self._connection = Connection(config, self._handle_frame, self._handle_close)
        self._handlers: Dict[str, List[Callable[..., Any]]] = defaultdict(list)
        self._session_id = int(time.time() * 1000)
        self._time_offset = 0
        self._last_cid = 0
        self._attach_waiters: Dict[str, "asyncio.Future[None]"] = {}
        self._version_checked = False
        self._running = False
        self._stopped = asyncio.Event()
        self._reconnect_task: Optional[asyncio.Task[None]] = None

    async def __aenter__(self) -> "Client":
        await self.start()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.stop()

    @property
    def connected(self) -> bool:
        return self._connection.connected

    @property
    def server_time(self) -> int:
        return int(time.time() * 1000) + self._time_offset

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stopped.clear()
        try:
            await self._connect()
        except BaseException:
            self._running = False
            self._stopped.set()
            await self._connection.close()
            raise

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            self._reconnect_task = None
        await self._connection.close()
        self._stopped.set()

    async def idle(self) -> None:
        await self._stopped.wait()

    async def set_ghost_mode(self, enabled: bool) -> None:
        self.config.ghost_mode = enabled
        if self.connected:
            await self._connection.ping()

    async def show_online(self, duration: float = 60.0) -> None:
        if self._connection.show_online(duration) and self.connected:
            await self._connection.ping()

    def on(self, event: str) -> Callable[[Handler], Handler]:
        def decorator(handler: Handler) -> Handler:
            self._handlers[event].append(handler)
            return handler

        return decorator

    def on_message(self, handler: Handler) -> Handler:
        return self.on("message")(handler)

    def on_message_edit(self, handler: Handler) -> Handler:
        return self.on("message_edit")(handler)

    def on_message_delete(self, handler: Handler) -> Handler:
        return self.on("message_delete")(handler)

    def on_presence(self, handler: Handler) -> Handler:
        return self.on("presence")(handler)

    def on_connect(self, handler: Handler) -> Handler:
        return self.on("connect")(handler)

    def on_disconnect(self, handler: Handler) -> Handler:
        return self.on("disconnect")(handler)

    def on_session_expired(self, handler: Handler) -> Handler:
        return self.on("session_expired")(handler)

    def on_raw(self, handler: Handler) -> Handler:
        return self.on("raw")(handler)

    async def _emit(self, event: str, *args: Any) -> None:
        for handler in list(self._handlers.get(event, ())):
            try:
                result = handler(*args)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.exception("Handler of the %s event failed", event)

    async def _request(self, opcode: Opcode, payload: Any = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        result = await self._connection.request(opcode, payload, timeout)
        return result if isinstance(result, dict) else {}

    async def _send(self, opcode: Opcode, payload: Any = None) -> None:
        await self._connection.send(opcode, payload)

    def _init_payload(self) -> Dict[str, Any]:
        user_agent = self.config.user_agent
        return {
            "userAgent": {
                "deviceType": "WEB",
                "pushDeviceType": "WEBPUSH",
                "locale": user_agent.locale,
                "deviceLocale": user_agent.device_locale,
                "osVersion": user_agent.os_version,
                "deviceName": user_agent.device_name,
                "headerUserAgent": user_agent.user_agent,
                "isPwa": False,
                "appVersion": user_agent.app_version,
                "screen": user_agent.screen,
                "timezone": user_agent.timezone,
            },
            "deviceId": self.config.device_id,
            "clientSessionId": Int64(self._session_id),
        }

    async def _connect(self) -> None:
        if self.config.auto_update_version and not self._version_checked:
            await update_app_version(self.config.user_agent, self.config.proxy)
            self._version_checked = True
        await self._connection.connect()
        await self._request(Opcode.INIT, self._init_payload())
        started = time.time()
        payload = await self._request(
            Opcode.AUTH,
            {
                "token": self.config.token,
                "chatsCount": self.config.chats_count,
                "interactive": self._connection.interactive,
                "chatsSync": 0,
                "contactsSync": 0,
                "presenceSync": 0,
                "draftsSync": 0,
            },
        )
        server_time = payload.get("time")
        if isinstance(server_time, int):
            self._time_offset = server_time - int((started + time.time()) * 500)
        self.me = Profile.parse(payload.get("profile"))
        self.chats = {}
        for chat_data in payload.get("chats") or []:
            chat = Chat.parse(chat_data)
            self.chats[chat.id] = chat
        logger.info("Logged in as %s (ID: %d)", self.me.full_name, self.me.id)
        await self._emit("connect")

    async def _handle_close(self, reason: str) -> None:
        await self._emit("disconnect", reason)
        if not self._running:
            return
        if not self.config.auto_reconnect:
            await self.stop()
            return
        if self._reconnect_task is None or self._reconnect_task.done():
            self._reconnect_task = asyncio.create_task(self._reconnect())

    async def _reconnect(self) -> None:
        delay = self.config.reconnect_delay
        while self._running:
            await asyncio.sleep(delay)
            try:
                await self._connection.close()
                await self._connect()
                logger.info("Reconnected")
                return
            except SessionExpiredError as error:
                logger.error("MAX session is no longer valid: %s", error)
                await self._emit("session_expired", error)
                await self.stop()
                return
            except Exception as error:
                logger.warning("Reconnect failed: %s, retrying in %.0f s", error, delay)
                delay = min(delay * 2, self.config.max_reconnect_delay)

    async def _handle_frame(self, frame: Frame) -> None:
        await self._emit("raw", frame)
        payload = frame.payload if isinstance(frame.payload, dict) else {}
        if frame.opcode == Opcode.ON_MESSAGE:
            await self._handle_message(payload)
        elif frame.opcode == Opcode.ON_PRESENCE:
            user_id = int(payload.get("userId") or 0)
            await self._emit("presence", Presence.parse(user_id, payload.get("presence")))
        elif frame.opcode == Opcode.ON_ATTACH_READY:
            self._handle_attach_ready(payload)

    async def _handle_message(self, payload: Dict[str, Any]) -> None:
        data = payload.get("message")
        if not isinstance(data, dict):
            return
        message = Message.parse(data, int(payload.get("chatId") or 0))
        if message.status == MessageStatus.EDITED:
            await self._emit("message_edit", message)
        elif message.status == MessageStatus.REMOVED:
            await self._emit("message_delete", message)
        else:
            await self._emit("message", message)
