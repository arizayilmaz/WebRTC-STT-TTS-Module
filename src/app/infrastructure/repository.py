"""In-memory session repository for the MVP."""

from __future__ import annotations

import asyncio

from app.domain.session import VoiceSession


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, VoiceSession] = {}
        self._lock = asyncio.Lock()

    async def add(self, session: VoiceSession) -> None:
        async with self._lock:
            self._sessions[session.id] = session

    async def get(self, session_id: str) -> VoiceSession | None:
        async with self._lock:
            return self._sessions.get(session_id)

    async def remove(self, session_id: str) -> None:
        async with self._lock:
            self._sessions.pop(session_id, None)

    async def list(self) -> list[VoiceSession]:
        async with self._lock:
            return list(self._sessions.values())


# Junior note: production can move this state to Redis or a sticky worker model.
