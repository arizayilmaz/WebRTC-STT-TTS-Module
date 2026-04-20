"""Client event publisher backed by WebRTC data channels plus in-memory history."""

from __future__ import annotations

import asyncio
import json

from aiortc import RTCDataChannel

from app.domain.events import ClientEvent


class ClientEventStreamAdapter:
    def __init__(self) -> None:
        self._channels: dict[str, RTCDataChannel] = {}
        self._history: dict[str, list[ClientEvent]] = {}
        self._lock = asyncio.Lock()

    async def attach_channel(self, session_id: str, channel: RTCDataChannel) -> None:
        async with self._lock:
            self._channels[session_id] = channel

    async def detach_channel(self, session_id: str) -> None:
        async with self._lock:
            self._channels.pop(session_id, None)

    async def publish(self, event: ClientEvent) -> None:
        encoded = json.dumps(event.to_dict(), ensure_ascii=False)
        async with self._lock:
            self._history.setdefault(event.session_id, []).append(event)
            channel = self._channels.get(event.session_id)
        if channel and channel.readyState == "open":
            channel.send(encoded)

    async def history(self, session_id: str) -> list[ClientEvent]:
        async with self._lock:
            return list(self._history.get(session_id, []))


# Junior note: a history buffer makes debugging possible even if the frontend misses an event.
