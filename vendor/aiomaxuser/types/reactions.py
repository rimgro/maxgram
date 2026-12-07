from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from ._utils import as_dict, as_int, as_list, as_optional_str, as_str


@dataclass
class Reactions:
    counters: Dict[str, int] = field(default_factory=dict)
    total: int = 0
    my_reaction: Optional[str] = None

    @classmethod
    def parse(cls, data: Any) -> "Reactions":
        data = as_dict(data)
        counters = {}
        for counter in as_list(data.get("counters")):
            counter = as_dict(counter)
            reaction = as_str(counter.get("reaction"))
            if reaction:
                counters[reaction] = as_int(counter.get("count"))
        return cls(counters=counters, total=as_int(data.get("totalCount")), my_reaction=as_optional_str(data.get("yourReaction")))


@dataclass
class ReactionUser:
    user_id: int
    reaction: str

    @classmethod
    def parse(cls, data: Any) -> "ReactionUser":
        data = as_dict(data)
        return cls(user_id=as_int(data.get("userId")), reaction=as_str(data.get("reaction")))
