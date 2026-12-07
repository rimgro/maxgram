"""``maxgram`` command line: login, daemon, chats, send, watch."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from .config import (
    ensure_api_key,
    generate_api_key,
    load_config,
    resolve_api_key,
    resolve_base_url,
    save_config,
)

DEFAULT_API_TIMEOUT = 30.0


class ApiError(RuntimeError):
    def __init__(self, status: Optional[int], message: str) -> None:
        super().__init__(message)
        self.status = status


class ApiClient:
    """Tiny stdlib HTTP client for maxgramd (no third-party deps)."""

    def __init__(self, base_url: str, api_key: str, timeout: float = DEFAULT_API_TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        request.add_header("Authorization", f"Bearer {self.api_key}")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            try:
                detail = json.loads(detail).get("error", detail)
            except (ValueError, AttributeError):
                pass
            raise ApiError(error.code, f"HTTP {error.code}: {detail}") from None
        except urllib.error.URLError as error:
            raise ApiError(None, f"cannot reach maxgramd at {self.base_url}: {error.reason}") from None
        return json.loads(body) if body else None

    def get(self, path: str, params: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Any:
        return self.request("GET", path, params=params, timeout=timeout)

    def post(self, path: str, payload: Dict[str, Any]) -> Any:
        return self.request("POST", path, payload=payload)


# --------------------------------------------------------------------- commands
def cmd_login(args: argparse.Namespace) -> int:
    config = load_config()
    token = args.token
    if not token:
        token = _prompt_secret("MAX web token: ").strip()
    if not token:
        print("error: a MAX web token is required", file=sys.stderr)
        return 2

    device_id = args.device_id
    if not device_id:
        suffix = f" [{config.device_id}]" if config.device_id else ""
        device_id = input(f"Device ID{suffix}: ").strip() or config.device_id
    if not device_id:
        print("error: a device ID is required", file=sys.stderr)
        return 2

    config.token = token
    config.device_id = device_id
    config.api_key = args.api_key or config.api_key or generate_api_key()
    path = save_config(config)
    print(f"Saved {path} (mode 0600)")
    print(f"Daemon API key: {config.api_key}")
    return 0


def cmd_daemon(args: argparse.Namespace) -> int:
    from .daemon import run_daemon

    config = load_config()
    if args.host:
        config.host = args.host
    if args.port is not None:
        config.port = args.port
    if args.fake:
        config.fake = True

    effective_fake = config.fake or os.environ.get("MAXGRAM_FAKE") == "1"
    had_key = bool(config.api_key)
    ensure_api_key(config)
    if not had_key:
        print(f"API key: {config.api_key}")

    if not effective_fake and (not config.token or not config.device_id):
        print("error: not logged in; run `maxgram login` or use `maxgram daemon --fake`", file=sys.stderr)
        return 2

    try:
        asyncio.run(run_daemon(config, host=args.host, port=args.port, fake=args.fake))
    except KeyboardInterrupt:
        return 130
    return 0


def cmd_chats(args: argparse.Namespace) -> int:
    client = _client(args)
    data = client.get("/chats")
    chats = data.get("chats", []) if isinstance(data, dict) else []
    if not chats:
        print("No MAX chats.")
        return 0
    for chat in chats:
        last = chat.get("last_message") or {}
        preview = (last.get("text") or "").replace("\n", " ")[:70]
        unread = chat.get("unread") or 0
        marker = f" ({unread} unread)" if unread else ""
        print(f"MAX [{chat.get('id')}] {chat.get('title')}{marker}: {preview}")
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    client = _client(args)
    data = client.post(f"/chats/{args.chat_id}/messages", {"text": args.text})
    message = data.get("message", {}) if isinstance(data, dict) else {}
    print(f"Sent MAX message {message.get('id')} to chat {args.chat_id}")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    client = _client(args)
    since = args.since
    print(f"Watching MAX events via {client.base_url} (Ctrl+C to stop)", flush=True)
    try:
        while True:
            data = client.get(
                "/events",
                params={"since": since, "timeout": args.timeout},
                timeout=args.timeout + 10,
            )
            if not isinstance(data, dict):
                continue
            if data.get("reset"):
                print(f"MAX daemon restarted; resetting cursor {since} -> 0", flush=True)
                since = 0
                continue
            for event in data.get("events", []):
                since = max(since, int(event.get("cursor", since)))
                _print_event(event)
            if not data.get("events"):
                since = max(since, int(data.get("cursor", since)))
    except KeyboardInterrupt:
        return 130


def _print_event(event: Dict[str, Any]) -> None:
    kind = event.get("type", "?")
    if kind == "status":
        state = "connected" if event.get("connected") else "disconnected"
        print(f"[{event.get('cursor')}] MAX status: {state}", flush=True)
        return
    message = event.get("message") or {}
    chat = event.get("chat") or {}
    title = chat.get("title") or message.get("chat_id")
    text = (message.get("text") or "").replace("\n", " ")
    sender = message.get("sender_name") or message.get("sender_id") or "?"
    print(f"[{event.get('cursor')}] MAX {kind} · {title} · {sender}: {text}", flush=True)


# ----------------------------------------------------------------------- utils
def _client(args: argparse.Namespace) -> ApiClient:
    config = load_config()
    url = args.url or resolve_base_url(config)
    key = args.api_key or resolve_api_key(config)
    if not key:
        raise ApiError(None, "no API key; run `maxgram login` or set MAXGRAM_API_KEY")
    return ApiClient(url, key)


def _prompt_secret(label: str) -> str:
    if sys.stdin.isatty():
        try:
            return getpass.getpass(label)
        except (EOFError, KeyboardInterrupt):
            raise
    return input(label)


def _add_client_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--url", help="daemon URL (default: MAXGRAM_URL or config host/port)")
    parser.add_argument("--api-key", help="daemon API key (default: MAXGRAM_API_KEY or config)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="maxgram",
        description="MAX messenger bridge: daemon, CLI, and exteraGram plugin support.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="save the MAX web token and device ID (0600 config)")
    login.add_argument("--token", help="MAX web session token (prompted when omitted)")
    login.add_argument("--device-id", help="MAX web device ID (prompted when omitted)")
    login.add_argument("--api-key", help="daemon API key (generated when omitted)")
    login.set_defaults(func=cmd_login)

    daemon = sub.add_parser("daemon", help="run maxgramd")
    daemon.add_argument("--host", help="bind address (default: 127.0.0.1)")
    daemon.add_argument("--port", type=int, help="bind port (default: 8787)")
    daemon.add_argument("--fake", action="store_true", default=None, help="use seeded fake MAX data")
    daemon.set_defaults(func=cmd_daemon)

    chats = sub.add_parser("chats", help="list MAX chats")
    _add_client_options(chats)
    chats.set_defaults(func=cmd_chats)

    send = sub.add_parser("send", help="send a text message")
    send.add_argument("chat_id", type=int)
    send.add_argument("text")
    _add_client_options(send)
    send.set_defaults(func=cmd_send)

    watch = sub.add_parser("watch", help="stream MAX events")
    watch.add_argument("--since", type=int, default=0, help="event cursor to start from")
    watch.add_argument("--timeout", type=float, default=25.0, help="long-poll timeout in seconds")
    _add_client_options(watch)
    watch.set_defaults(func=cmd_watch)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ApiError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
