"""Audio domain objects keep raw PCM handling separate from transports."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque


@dataclass(frozen=True)
class AudioFrame:
    pcm: bytes
    sample_rate: int
    channels: int
    duration_ms: int
    timestamp_ms: int

    def validate(self) -> None:
        if not self.pcm:
            raise ValueError("audio frame is empty")
        if self.sample_rate <= 0:
            raise ValueError("sample_rate must be positive")
        if self.channels != 1:
            raise ValueError("only mono PCM is supported in the MVP")
        if self.duration_ms not in {10, 20, 30}:
            raise ValueError("webrtcvad supports only 10, 20, or 30 ms frames")


@dataclass
class AudioBuffer:
    max_duration_ms: int
    frames: Deque[AudioFrame] = field(default_factory=deque)
    duration_ms: int = 0

    def append(self, frame: AudioFrame) -> None:
        frame.validate()
        self.frames.append(frame)
        self.duration_ms += frame.duration_ms
        self._trim()

    def clear(self) -> None:
        self.frames.clear()
        self.duration_ms = 0

    def pcm_bytes(self) -> bytes:
        return b"".join(frame.pcm for frame in self.frames)

    def extend_from(self, other: "AudioBuffer") -> None:
        for frame in other.frames:
            self.append(frame)

    def _trim(self) -> None:
        while self.duration_ms > self.max_duration_ms and self.frames:
            removed = self.frames.popleft()
            self.duration_ms -= removed.duration_ms


# Junior note: AudioBuffer trims by duration, not frame count, because frame sizes can vary.
