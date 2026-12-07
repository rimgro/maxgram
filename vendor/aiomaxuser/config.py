from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/158.0.0.0 YaBrowser/26.11.2.1267 Safari/537.36"
)


@dataclass
class UserAgent:
    user_agent: str = DEFAULT_USER_AGENT
    sec_ch_ua: str = '"Chromium";v="158", "Not.A/Brand";v="24", "YaBrowser";v="26.11", "Yowser";v="2.5"'
    sec_ch_ua_platform: str = '"Windows"'
    accept_language: str = "ru,en;q=0.9"
    locale: str = "ru"
    device_locale: str = "ru"
    os_version: str = "Windows"
    device_name: str = "Yandex Browser 26.11.2.1267"
    app_version: str = "26.12.2"
    screen: str = "1080x1920 1.0x"
    timezone: str = "Europe/Moscow"


@dataclass
class Config:
    token: str
    device_id: str
    user_agent: UserAgent = field(default_factory=UserAgent)
    proxy: Optional[str] = None
    ghost_mode: bool = False
    auto_update_version: bool = True
    auto_reconnect: bool = True
    reconnect_delay: float = 5.0
    max_reconnect_delay: float = 60.0
    request_timeout: float = 15.0
    ping_interval: float = 30.0
    ping_timeout: float = 90.0
    chats_count: int = 40
