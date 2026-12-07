from __future__ import annotations

from typing import Any, Optional

SESSION_ERROR_CODES = frozenset({"login.token", "login.blocked", "login.flood", "user.not.found"})


class MaxUserApiError(Exception):
    pass


class ConnectionClosedError(MaxUserApiError):
    pass


class RequestTimeoutError(MaxUserApiError):
    pass


class InvalidResponseError(MaxUserApiError):
    pass


class UploadError(MaxUserApiError):
    pass


class ServerError(MaxUserApiError):
    def __init__(self, code: str, message: str = "", localized_message: str = "") -> None:
        self.code = code
        self.message = message
        self.localized_message = localized_message
        text = localized_message or message
        super().__init__(f"{code}: {text}" if code and text else code or text or "server error")

    @classmethod
    def from_payload(cls, payload: Optional[Any]) -> "ServerError":
        data = payload if isinstance(payload, dict) else {}
        error_class = SessionExpiredError if data.get("error") in SESSION_ERROR_CODES else cls
        return error_class(
            code=data.get("error", ""),
            message=data.get("message", ""),
            localized_message=data.get("localizedMessage", ""),
        )


class SessionExpiredError(ServerError):
    pass
