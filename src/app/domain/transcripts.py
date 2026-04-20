"""Small transcript and media value objects used by the orchestrator."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Utterance:
    id: str
    pcm: bytes
    sample_rate: int
    duration_ms: int


@dataclass(frozen=True)
class PartialTranscript:
    text: str
    confidence: float | None = None


@dataclass(frozen=True)
class FinalTranscript:
    text: str
    confidence: float | None = None


@dataclass(frozen=True)
class AssistantReplyChunk:
    text: str
    is_final: bool = False


@dataclass(frozen=True)
class TtsChunk:
    id: str
    text: str
    wav_bytes: bytes
    sample_rate: int


# Junior note: value objects make event payloads and tests explicit.
