"""Application ports define what infrastructure must provide."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from app.domain.audio import AudioFrame
from app.domain.events import ClientEvent
from app.domain.session import VoiceSession
from app.domain.transcripts import FinalTranscript, PartialTranscript, TtsChunk, Utterance


class SessionRepository(Protocol):
    async def add(self, session: VoiceSession) -> None: ...
    async def get(self, session_id: str) -> VoiceSession | None: ...
    async def remove(self, session_id: str) -> None: ...
    async def list(self) -> list[VoiceSession]: ...


class EventPublisher(Protocol):
    async def publish(self, event: ClientEvent) -> None: ...


class VoiceActivityDetector(Protocol):
    def is_speech(self, frame: AudioFrame) -> bool: ...


class PartialTranscriber(Protocol):
    async def transcribe_partial(self, pcm: bytes, sample_rate: int) -> PartialTranscript: ...


class FinalTranscriber(Protocol):
    async def transcribe_final(self, utterance: Utterance) -> FinalTranscript: ...


class LlmStreamer(Protocol):
    def stream_reply(self, prompt: str) -> AsyncIterator[str]: ...


class TtsSynthesizer(Protocol):
    async def synthesize(self, text: str) -> TtsChunk: ...


class AudioOutput(Protocol):
    async def enqueue(self, chunk: TtsChunk) -> None: ...
    async def clear(self) -> None: ...


class TempAudioStorage(Protocol):
    async def write_wav(self, pcm: bytes, sample_rate: int, prefix: str) -> str: ...
    async def cleanup_session(self, session_id: str) -> None: ...


class Logger(Protocol):
    def info(self, message: str, **fields: Any) -> None: ...
    def warning(self, message: str, **fields: Any) -> None: ...
    def error(self, message: str, **fields: Any) -> None: ...


# Junior note: ports let tests use fakes while production uses real adapters.
