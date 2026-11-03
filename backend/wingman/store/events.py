"""In-process publish/subscribe for live UI updates (served as Server-Sent Events)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, project_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subscribers[project_id].add(queue)
        return queue

    def unsubscribe(self, project_id: str, queue: asyncio.Queue) -> None:
        self._subscribers[project_id].discard(queue)

    def publish(self, project_id: str, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers[project_id]):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass  # a stalled browser tab must not block the agents
