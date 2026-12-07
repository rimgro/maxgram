"""Threaded MAX engine for the standalone (all-in-plugin) mode.

``aiomaxuser`` is asynchronous. exteraGram plugin code mostly runs on the
Android UI thread and must never block it on network I/O. This module owns one
background thread with a private asyncio loop and exposes a small synchronous,
thread-safe API:

    start(), stop(), status()
    chats(), messages(chat_id, limit), send(chat_id, text)
    events  - a queue.Queue of {"type", "message", "chat"} dicts

Every method which talks to MAX may block the *calling* thread. Call it from a
worker thread, never from the UI thread.
"""

from __future__ import annotations

import asyncio
import queue
import sys
import threading
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ClientFactory = Callable[[str, str], Any]


class EmbeddedError(RuntimeError):
    """The embedded engine is stopped, failed, or rejected a request."""


def ensure_vendor_on_path() -> Optional[str]:
    """Put the bundled pure-Python engine on ``sys.path``.

    Supports both the repo checkout (``plugin/../vendor``) and the built Elyx
    archive (``plugin/vendor``). Returns the path that was found, if any.
    """
    here = Path(__file__).resolve().parent
    for candidate in (here / "vendor", here.parent / "vendor"):
        if candidate.is_dir():
            path = str(candidate)
            if path not in sys.path:
                sys.path.insert(0, path)
            return path
    return None


def default_client_factory(token: str, device_id: str) -> Any:
    ensure_vendor_on_path()
    from aiomaxuser import Client, Config as MaxConfig

    return Client(MaxConfig(token=token, device_id=device_id))


def _status_value(value: Any) -> str:
    return str(getattr(value, "value", value) or "normal").lower()


def message_to_dict(message: Any, me_id: Optional[int]) -> Dict[str, Any]:
    """Convert an aiomaxuser Message into the daemon's JSON shape."""
    sender_id = int(getattr(message, "sender_id", 0) or 0)
    if me_id is not None and sender_id == me_id:
        sender_name = "You"
    elif sender_id:
        sender_name = f"User {sender_id}"
    else:
        sender_name = "MAX"
    return {
        "id": int(getattr(message, "id", 0) or 0),
        "chat_id": int(getattr(message, "chat_id", 0) or 0),
        "sender_id": sender_id,
        "sender_name": sender_name,
        "text": getattr(message, "text", "") or "",
        "time": int(getattr(message, "time", 0) or 0),
        "status": _status_value(getattr(message, "status", "normal")),
    }


def chat_to_dict(chat: Any, me_id: Optional[int]) -> Dict[str, Any]:
    """Convert an aiomaxuser Chat into the daemon's JSON shape."""
    raw = getattr(chat, "raw", {}) or {}
    unread = raw.get("unread") or raw.get("unreadCount") or 0
    try:
        unread = int(unread)
    except (TypeError, ValueError):
        unread = 0
    last_message = getattr(chat, "last_message", None)
    return {
        "id": int(getattr(chat, "id", 0) or 0),
        "title": getattr(chat, "title", "") or f"Chat {getattr(chat, 'id', '?')}",
        "type": str(getattr(getattr(chat, "type", ""), "value", getattr(chat, "type", ""))),
        "unread": unread,
        "last_message": message_to_dict(last_message, me_id) if last_message is not None else None,
    }


class EmbeddedBackend:
    """Run one MAX client in a dedicated asyncio thread."""

    name = "embedded"

    def __init__(
        self,
        token: str,
        device_id: str,
        client_factory: Optional[ClientFactory] = None,
        chats_count: int = 40,
    ) -> None:
        self.token = (token or "").strip()
        self.device_id = (device_id or "").strip()
        self._client_factory = client_factory or default_client_factory
        self._chats_count = chats_count
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_stop: Optional[asyncio.Event] = None
        self._client: Any = None
        self._state = "stopped"
        self._error: Optional[str] = None
        self._me: Optional[Dict[str, Any]] = None
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stop_requested = threading.Event()
        self.events: "queue.Queue[Dict[str, Any]]" = queue.Queue()

    # ------------------------------------------------------------- lifecycle
    @property
    def loop(self) -> Optional[asyncio.AbstractEventLoop]:
        return self._loop

    @property
    def running(self) -> bool:
        thread = self._thread
        return bool(thread is not None and thread.is_alive())

    def start(self) -> "EmbeddedBackend":
        """Start the engine thread. Returns immediately; no network on caller."""
        if self.running:
            return self
        if not self.token or not self.device_id:
            self._set_state("error", "MAX token/device ID are missing")
            self._ready.set()
            return self
        self._stop_requested.clear()
        self._ready.clear()
        self._set_state("starting", None)
        self._thread = threading.Thread(target=self._run, name="maxgram-embedded", daemon=True)
        self._thread.start()
        return self

    def wait_ready(self, timeout: float = 15.0) -> bool:
        """Wait for the first connect attempt to finish (for worker threads)."""
        return self._ready.wait(timeout)

    def stop(self, timeout: float = 10.0) -> bool:
        """Ask the loop to close; returns True when the thread has exited."""
        self._stop_requested.set()
        loop = self._loop
        stop_event = self._loop_stop
        if loop is not None and loop.is_running() and stop_event is not None:
            try:
                loop.call_soon_threadsafe(stop_event.set)
            except RuntimeError:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        alive = bool(thread is not None and thread.is_alive())
        if not alive:
            self._thread = None
            with self._lock:
                if self._state != "error":
                    self._state = "stopped"
        return not alive

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "connected": self._state == "connected",
                "backend": self.name,
                "error": self._error,
                "me": self._me,
            }

    # --------------------------------------------------------------- thread
    def _set_state(self, state: str, error: Optional[str] = None) -> None:
        with self._lock:
            self._state = state
            self._error = error

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        except BaseException as error:  # noqa: BLE001 - surfaced through status()
            self._set_state("error", str(error) or error.__class__.__name__)
        finally:
            try:
                pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except BaseException:  # noqa: BLE001 - best-effort loop cleanup
                pass
            self._loop = None
            self._client = None
            with self._lock:
                if self._state != "error":
                    self._state = "stopped"
            self._ready.set()
            loop.close()

    async def _main(self) -> None:
        self._loop_stop = asyncio.Event()
        if self._stop_requested.is_set():
            self._loop_stop.set()
        client = self._client_factory(self.token, self.device_id)
        self._client = client
        client.on_message(self._on_message)
        client.on_message_edit(self._on_message_edit)
        client.on_message_delete(self._on_message_delete)
        client.on_connect(self._on_connect)
        client.on_disconnect(self._on_disconnect)

        try:
            await client.start()
        except BaseException:
            try:
                await client.stop()
            except BaseException:  # noqa: BLE001 - original error wins
                pass
            raise

        me = getattr(client, "me", None)
        if me is not None:
            self._me = {
                "id": getattr(me, "id", None),
                "name": getattr(me, "full_name", None),
                "username": getattr(me, "username", None),
            }
        self._set_state("connected", None)
        self._ready.set()

        try:
            await self._loop_stop.wait()
        finally:
            await client.stop()

    # -------------------------------------------------------------- events
    async def _on_connect(self) -> None:
        self._set_state("connected", None)

    async def _on_disconnect(self, reason: str = "") -> None:
        if not self._stop_requested.is_set():
            self._set_state("disconnected", reason or None)

    async def _on_message(self, message: Any) -> None:
        self._put_event("message_new", message)

    async def _on_message_edit(self, message: Any) -> None:
        self._put_event("message_edit", message)

    async def _on_message_delete(self, message: Any) -> None:
        self._put_event("message_delete", message)

    def _me_id(self) -> Optional[int]:
        me = self._me
        return int(me["id"]) if me and me.get("id") is not None else None

    def _chat_summary(self, chat_id: int) -> Dict[str, Any]:
        client = self._client
        if client is not None:
            chat = getattr(client, "chats", {}).get(chat_id)
            if chat is not None:
                return chat_to_dict(chat, self._me_id())
        return {"id": int(chat_id), "title": f"Chat {chat_id}", "type": "DIALOG", "unread": 0, "last_message": None}

    def _put_event(self, event_type: str, message: Any) -> None:
        chat_id = int(getattr(message, "chat_id", 0) or 0)
        self.events.put(
            {
                "type": event_type,
                "message": message_to_dict(message, self._me_id()),
                "chat": self._chat_summary(chat_id),
            }
        )

    def drain_events(self, max_items: Optional[int] = None) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        while max_items is None or len(items) < max_items:
            try:
                items.append(self.events.get_nowait())
            except queue.Empty:
                break
        return items

    # --------------------------------------------------------------- calls
    def _require_client(self) -> Any:
        with self._lock:
            state = self._state
        if self._client is None or state != "connected":
            raise EmbeddedError(f"MAX engine is not connected ({state})")
        return self._client

    def _call(self, coro: Any, timeout: float = 30.0) -> Any:
        loop = self._loop
        if loop is None or not loop.is_running():
            coro.close()
            raise EmbeddedError("MAX engine is not running")
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        try:
            return future.result(timeout)
        except FutureTimeout:
            future.cancel()
            raise EmbeddedError("MAX request timed out") from None
        except EmbeddedError:
            raise
        except Exception as error:  # noqa: BLE001 - keep a simple sync API
            raise EmbeddedError(str(error) or error.__class__.__name__) from error

    def chats(self) -> List[Dict[str, Any]]:
        return self._call(self._chats())

    async def _chats(self) -> List[Dict[str, Any]]:
        client = self._require_client()
        me_id = self._me_id()
        chats = [chat_to_dict(chat, me_id) for chat in client.chats.values()]
        chats.sort(
            key=lambda chat: (
                (chat.get("last_message") or {}).get("time", 0),
                chat.get("id", 0),
            ),
            reverse=True,
        )
        return chats

    def messages(self, chat_id: int, limit: int = 30) -> List[Dict[str, Any]]:
        return self._call(self._messages(int(chat_id), max(1, int(limit))))

    async def _messages(self, chat_id: int, limit: int) -> List[Dict[str, Any]]:
        client = self._require_client()
        try:
            await client.open_chat(chat_id)
        except Exception:  # noqa: BLE001 - subscription is best-effort
            pass
        messages = await client.get_history(chat_id, limit=limit)
        me_id = self._me_id()
        return [message_to_dict(message, me_id) for message in messages]

    def send(self, chat_id: int, text: str) -> Dict[str, Any]:
        return self._call(self._send(int(chat_id), text))

    async def _send(self, chat_id: int, text: str) -> Dict[str, Any]:
        client = self._require_client()
        message = await client.send_message(chat_id, text)
        return message_to_dict(message, self._me_id())
