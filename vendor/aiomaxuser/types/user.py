from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ._utils import as_dict, as_int, as_list, as_optional_int, as_optional_str, as_str


@dataclass
class User:
    id: int
    first_name: str = ""
    last_name: str = ""
    phone: Optional[int] = None
    description: Optional[str] = None
    link: Optional[str] = None
    photo_url: Optional[str] = None
    photo_id: Optional[int] = None
    account_status: int = 0
    update_time: Optional[int] = None
    options: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def full_name(self) -> str:
        return " ".join(part for part in (self.first_name, self.last_name) if part) or str(self.id)

    @classmethod
    def parse(cls, data: Any) -> "User":
        data = as_dict(data)
        names = [as_dict(name) for name in as_list(data.get("names"))]
        name = names[0] if names else {}
        return cls(
            id=as_int(data.get("id")),
            first_name=as_str(name.get("firstName")),
            last_name=as_str(name.get("lastName")),
            phone=as_optional_int(data.get("phone")),
            description=as_optional_str(data.get("description")),
            link=as_optional_str(data.get("link")),
            photo_url=as_optional_str(data.get("baseUrl")),
            photo_id=as_optional_int(data.get("photoId")),
            account_status=as_int(data.get("accountStatus")),
            update_time=as_optional_int(data.get("updateTime")),
            options=[option for option in as_list(data.get("options")) if isinstance(option, str)],
            raw=data,
        )


@dataclass
class Profile(User):
    profile_options: List[str] = field(default_factory=list)

    @classmethod
    def parse(cls, data: Any) -> "Profile":
        data = as_dict(data)
        user = User.parse(data.get("contact"))
        return cls(
            **{key: value for key, value in user.__dict__.items() if key != "raw"},
            profile_options=[option for option in as_list(data.get("profileOptions")) if isinstance(option, str)],
            raw=data,
        )
