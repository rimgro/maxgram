from __future__ import annotations

import logging
import re
from collections import deque
from typing import Optional
from urllib.parse import urljoin

import httpx

from .config import UserAgent

MAX_WEB_URL = "https://web.max.ru/"
MAX_SCANNED_SCRIPTS = 60
TIMEOUT = 15.0

APP_ENTRY_PATTERN = re.compile(r"_app/immutable/entry/app\.[\w-]+\.js")
ROOT_NODE_PATTERN = re.compile(r"nodes/0\.[\w-]+\.js")
SCRIPT_IMPORT_PATTERN = re.compile(r'"(\.{1,2}/[\w./-]+\.js)"')
APP_VERSION_PATTERN = re.compile(r"`wss://[\w.-]+/websocket`,[\w$]+=`(\d+(?:\.\d+){1,3})`")

logger = logging.getLogger("aiomaxuser.versions")


async def fetch_app_version(user_agent: UserAgent, proxy: Optional[str] = None) -> str:
    headers = {"User-Agent": user_agent.user_agent}
    async with httpx.AsyncClient(headers=headers, proxy=proxy, timeout=TIMEOUT, follow_redirects=True) as http:
        async def fetch(url: str) -> str:
            response = await http.get(url)
            response.raise_for_status()
            return response.text

        entry = APP_ENTRY_PATTERN.search(await fetch(MAX_WEB_URL))
        if entry is None:
            raise ValueError("application entry not found")
        node = ROOT_NODE_PATTERN.search(await fetch(MAX_WEB_URL + entry.group(0)))
        if node is None:
            raise ValueError("root node not found")

        root = MAX_WEB_URL + "_app/immutable/" + node.group(0)
        queue = deque([root])
        visited = {root}
        scanned = 0
        while queue and scanned < MAX_SCANNED_SCRIPTS:
            url = queue.popleft()
            scanned += 1
            script = await fetch(url)
            match = APP_VERSION_PATTERN.search(script)
            if match:
                return match.group(1)
            for path in SCRIPT_IMPORT_PATTERN.findall(script):
                next_url = urljoin(url, path)
                if next_url not in visited:
                    visited.add(next_url)
                    queue.append(next_url)
    raise ValueError("version not found")


async def update_app_version(user_agent: UserAgent, proxy: Optional[str] = None) -> None:
    try:
        version = await fetch_app_version(user_agent, proxy)
    except Exception as error:
        logger.warning("Failed to get the current MAX version, using %s: %s", user_agent.app_version, error)
        return
    if version != user_agent.app_version:
        logger.info("MAX version updated: %s -> %s", user_agent.app_version, version)
        user_agent.app_version = version
