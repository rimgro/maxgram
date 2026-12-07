from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def as_optional_int(value: Any) -> Optional[int]:
    return None if value is None else as_int(value)


def as_str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def as_optional_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def to_datetime(milliseconds: Optional[int]) -> Optional[datetime]:
    if not milliseconds:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
