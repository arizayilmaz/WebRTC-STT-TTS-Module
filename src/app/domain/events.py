"""Client event envelope shared by WebRTC data channels and HTTP debug APIs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.domain.enums import EventType


@dataclass(frozen=True)
class ClientEvent:
    event_type: EventType
    session_id: str
    sequence_no: int
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type.value,
            "session_id": self.session_id,
            "sequence_no": self.sequence_no,
            "timestamp": self.timestamp.isoformat(),
            "payload": self.payload,
        }


# Junior note: a single envelope makes frontend event handling predictable.
