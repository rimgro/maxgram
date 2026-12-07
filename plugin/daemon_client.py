"""Small stdlib-only client for maxgramd (daemon mode)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

DEFAULT_URL = "http://127.0.0.1:8787"


class DaemonError(RuntimeError):
    pass


# Backwards-compatible alias for code/tests written before the module split.
_DaemonError = DaemonError


class DaemonClient:
    """stdlib-only client for maxgramd (urllib, no extra imports)."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 20.0) -> None:
        url = (base_url or DEFAULT_URL).strip().rstrip("/")
        if "://" not in url:
            url = "http://" + url
        self.base_url = url
        self.api_key = (api_key or "").strip()
        self.timeout = timeout

    def _request(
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
        if self.api_key:
            request.add_header("Authorization", "Bearer " + self.api_key)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            try:
                detail = json.loads(detail).get("error", detail)
            except (ValueError, AttributeError):
                pass
            raise DaemonError(f"HTTP {error.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise DaemonError(f"Cannot reach maxgramd at {self.base_url}: {reason}") from None
        return json.loads(raw) if raw else None

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health", timeout=10)

    def chats(self) -> List[Dict[str, Any]]:
        data = self._request("GET", "/chats")
        return data.get("chats", []) if isinstance(data, dict) else []

    def messages(self, chat_id: int, limit: int = 30) -> Dict[str, Any]:
        return self._request(
            "GET",
            f"/chats/{int(chat_id)}/messages",
            params={"limit": int(limit)},
        )

    def send(self, chat_id: int, text: str) -> Dict[str, Any]:
        return self._request("POST", f"/chats/{int(chat_id)}/messages", payload={"text": text})

    def events(self, since: int = 0, timeout: float = 20.0) -> Dict[str, Any]:
        return self._request(
            "GET",
            "/events",
            params={"since": int(since), "timeout": float(timeout)},
            timeout=float(timeout) + 10,
        )
