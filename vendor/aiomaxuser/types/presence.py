from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from ..enums import PresenceStatus
from ._utils import as_dict, as_int, to_datetime


@dataclass
class Presence:
    user_id: int
    status: PresenceStatus
    seen: Optional[int] = None

    @property
    def online(self) -> bool:
        return self.status == PresenceStatus.ONLINE

    @property
    def last_seen(self) -> Optional[datetime]:
        return to_datetime(self.seen * 1000) if self.seen else None

    @classmethod
    def parse(cls, user_id: int, data: Any) -> "Presence":
        data = as_dict(data)
        status = PresenceStatus.ONLINE if as_int(data.get("status")) == PresenceStatus.ONLINE else PresenceStatus.OFFLINE
        seen = as_int(data.get("seen")) or None
        return cls(user_id=user_id, status=status, seen=seen)
