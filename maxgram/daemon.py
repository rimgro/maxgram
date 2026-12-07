"""maxgramd: HTTP daemon wrapping a MAX backend.

Endpoints (all require ``Authorization: Bearer <api_key>`` or ``X-API-Key``):

    GET  /health
    GET  /chats
    GET  /chats/{id}/messages?limit=30
    POST /chats/{id}/messages   {"text": "..."}
    GET  /events?since=<cursor>&timeout=25

The default bind is ``127.0.0.1``. Remote access belongs behind a TLS
reverse proxy; this daemon deliberately does not implement TLS.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import signal
from dataclasses import dataclass
from typing import Any, Optional

from aiohttp import web

from .backends.base import Backend, BackendNotConnected, ChatNotFound
from .backends.fake import FakeBackend
from .config import Config
from .events import EventBus

logger = logging.getLogger(__name__)

MAX_EVENT_TIMEOUT = 60.0
MAX_MESSAGE_LIMIT = 200

BACKEND_KEY = web.AppKey("backend", Backend)
BUS_KEY = web.AppKey("bus", EventBus)
START_ERROR_KEY = web.AppKey("start_error", str)


def build_backend(config: Config, fake: Optional[bool] = None) -> Backend:
    """Pick a backend: explicit flag > ``MAXGRAM_FAKE`` > config > real."""
    use_fake = config.fake if fake is None else fake
    if os.environ.get("MAXGRAM_FAKE") == "1":
        use_fake = True
    if use_fake:
        return FakeBackend()
    from .backends.aiomaxuser_backend import AIMaxUserBackend

    return AIMaxUserBackend(config.token, config.device_id)


def _extract_api_key(request: web.Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        value = header[7:].strip()
        if value:
            return value
    return request.headers.get("X-API-Key")


def _make_auth_middleware(api_key: str):
    @web.middleware
    async def auth_middleware(request: web.Request, handler):
        supplied = _extract_api_key(request)
        if not supplied or not hmac.compare_digest(supplied, api_key):
            return web.json_response({"error": "unauthorized"}, status=401)
        return await handler(request)

    return auth_middleware


def _error(message: str, status: int) -> web.Response:
    return web.json_response({"error": message}, status=status)


async def _health(request: web.Request) -> web.Response:
    backend: Backend = request.app[BACKEND_KEY]
    me: Optional[dict[str, Any]] = None
    if backend.connected:
        try:
            me = await backend.me()
        except Exception:  # noqa: BLE001 - health must never fail
            me = None
    payload: dict[str, Any] = {
        "ok": True,
        "connected": backend.connected,
        "me": me,
        "backend": backend.name,
    }
    start_error = request.app.get(START_ERROR_KEY)
    if start_error:
        payload["error"] = start_error
    return web.json_response(payload)


async def _chats(request: web.Request) -> web.Response:
    backend: Backend = request.app[BACKEND_KEY]
    if not backend.connected:
        return _error("MAX backend is not connected", 503)
    chats = await backend.list_chats()
    return web.json_response({"chats": [chat.to_dict() for chat in chats]})


async def _messages(request: web.Request) -> web.Response:
    backend: Backend = request.app[BACKEND_KEY]
    if not backend.connected:
        return _error("MAX backend is not connected", 503)

    try:
        chat_id = int(request.match_info["chat_id"])
    except (KeyError, ValueError):
        return _error("invalid chat id", 400)

    raw_limit = request.query.get("limit", "30")
    try:
        limit = int(raw_limit)
    except ValueError:
        return _error("limit must be an integer", 400)
    if not 1 <= limit <= MAX_MESSAGE_LIMIT:
        return _error(f"limit must be between 1 and {MAX_MESSAGE_LIMIT}", 400)

    try:
        messages = await backend.get_messages(chat_id, limit=limit)
    except ChatNotFound:
        return _error(f"chat {chat_id} not found", 404)
    except BackendNotConnected:
        return _error("MAX backend is not connected", 503)
    return web.json_response({"chat_id": chat_id, "messages": [message.to_dict() for message in messages]})


async def _send(request: web.Request) -> web.Response:
    backend: Backend = request.app[BACKEND_KEY]
    if not backend.connected:
        return _error("MAX backend is not connected", 503)

    try:
        chat_id = int(request.match_info["chat_id"])
    except (KeyError, ValueError):
        return _error("invalid chat id", 400)

    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError):
        return _error("body must be JSON", 400)
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        return _error("text is required", 400)

    try:
        message = await backend.send_message(chat_id, text)
    except ChatNotFound:
        return _error(f"chat {chat_id} not found", 404)
    except BackendNotConnected:
        return _error("MAX backend is not connected", 503)
    return web.json_response({"message": message.to_dict()}, status=201)


async def _events(request: web.Request) -> web.Response:
    bus: EventBus = request.app[BUS_KEY]
    try:
        since = int(request.query.get("since", "0"))
    except ValueError:
        return _error("since must be an integer", 400)
    if since < 0:
        return _error("since must be >= 0", 400)

    try:
        timeout = float(request.query.get("timeout", "25"))
    except ValueError:
        return _error("timeout must be a number", 400)
    if timeout < 0:
        return _error("timeout must be >= 0", 400)
    timeout = min(timeout, MAX_EVENT_TIMEOUT)

    result = await bus.wait(since=since, timeout=timeout)
    return web.json_response(result)


def create_app(config: Config, backend: Backend, bus: Optional[EventBus] = None) -> web.Application:
    if not config.api_key:
        raise ValueError("an API key is required; run `maxgram login` or start the daemon once")

    bus = bus or EventBus()
    app = web.Application(middlewares=[_make_auth_middleware(config.api_key)])
    app[BACKEND_KEY] = backend
    app[BUS_KEY] = bus

    app.router.add_get("/health", _health)
    app.router.add_get("/chats", _chats)
    app.router.add_get("/chats/{chat_id}/messages", _messages)
    app.router.add_post("/chats/{chat_id}/messages", _send)
    app.router.add_get("/events", _events)

    async def on_startup(app: web.Application) -> None:
        backend.set_event_sink(bus.publish)
        try:
            await backend.start()
        except Exception as error:  # noqa: BLE001 - keep the API up for diagnosis
            logger.warning("Backend failed to start: %s", error)
            app[START_ERROR_KEY] = str(error)
            await bus.publish("status", {"connected": False, "backend": backend.name, "error": str(error)})
        else:
            await bus.publish("status", {"connected": backend.connected, "backend": backend.name})

    async def on_cleanup(app: web.Application) -> None:
        await backend.stop()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


@dataclass
class DaemonHandle:
    runner: web.AppRunner
    site: web.TCPSite
    bus: EventBus
    backend: Backend
    host: str
    port: int

    @property
    def url(self) -> str:
        host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        return f"http://{host}:{self.port}"

    async def stop(self) -> None:
        await self.site.stop()
        await self.runner.cleanup()


async def start_daemon(
    config: Config,
    host: Optional[str] = None,
    port: Optional[int] = None,
    backend: Optional[Backend] = None,
) -> DaemonHandle:
    backend = backend or build_backend(config)
    bus = EventBus()
    app = create_app(config, backend, bus)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host or config.host, config.port if port is None else port)
    await site.start()
    bound_host, bound_port = runner.addresses[0][:2]
    return DaemonHandle(
        runner=runner,
        site=site,
        bus=bus,
        backend=backend,
        host=str(bound_host),
        port=int(bound_port),
    )


async def run_daemon(
    config: Config,
    host: Optional[str] = None,
    port: Optional[int] = None,
    fake: Optional[bool] = None,
) -> None:
    handle = await start_daemon(config, host=host, port=port, backend=build_backend(config, fake))
    print(f"maxgramd listening on {handle.url} ({handle.backend.name} backend)", flush=True)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # pragma: no cover - Windows
            pass
    try:
        await stop.wait()
    finally:
        await handle.stop()
