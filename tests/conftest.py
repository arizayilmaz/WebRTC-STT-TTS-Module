"""Test fixtures for application-level orchestration."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.application.session_service import VoiceSessionService
from app.domain.audio import AudioFrame
from app.domain.events import ClientEvent
from app.domain.transcripts import FinalTranscript, PartialTranscript, TtsChunk, Utterance
from app.infrastructure.repository import InMemorySessionRepository
from app.infrastructure.settings import Settings


class FakeEvents:
    def __init__(self) -> None:
        self.items: list[ClientEvent] = []

    async def publish(self, event: ClientEvent) -> None:
        self.items.append(event)


class FakeVad:
    def __init__(self, speech: bool = True) -> None:
        self.speech = speech

    def is_speech(self, frame: AudioFrame) -> bool:
        frame.validate()
        return self.speech


class FakePartialStt:
    def __init__(self) -> None:
        self.calls = 0

    async def transcribe_partial(self, pcm: bytes, sample_rate: int) -> PartialTranscript:
        self.calls += 1
        return PartialTranscript(text=f"partial-{self.calls}")


class FakeFinalStt:
    async def transcribe_final(self, utterance: Utterance) -> FinalTranscript:
        return FinalTranscript(text="hello assistant")


class FakeLlm:
    def __init__(self) -> None:
        self.cancelled = False

    async def stream_reply(self, prompt: str) -> AsyncIterator[str]:
        try:
            for token in ["Hello ", "there. ", "How ", "can I help?"]:
                yield token
        except Exception:
            self.cancelled = True
            raise


class FakeTts:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def synthesize(self, text: str) -> TtsChunk:
        self.calls.append(text)
        return TtsChunk(id=str(len(self.calls)), text=text, wav_bytes=b"RIFF", sample_rate=16000)


class FakeStorage:
    def __init__(self) -> None:
        self.cleaned: list[str] = []

    async def write_wav(self, pcm: bytes, sample_rate: int, prefix: str) -> str:
        return f"/tmp/{prefix}.wav"

    async def cleanup_session(self, session_id: str) -> None:
        self.cleaned.append(session_id)


class FakeLogger:
    def info(self, message: str, **fields: object) -> None:
        pass

    def warning(self, message: str, **fields: object) -> None:
        pass

    def error(self, message: str, **fields: object) -> None:
        pass


@pytest.fixture
def settings() -> Settings:
    return Settings(
        mock_stt=True,
        mock_tts=True,
        mock_llm=True,
        partial_transcription_interval_ms=100,
        silence_timeout_ms=100,
        min_speech_ms=40,
        speech_start_min_ms=40,
        pre_speech_padding_ms=40,
        tts_min_words=2,
    )


@pytest.fixture
def service_parts(settings: Settings) -> dict[str, object]:
    repo = InMemorySessionRepository()
    events = FakeEvents()
    partial = FakePartialStt()
    llm = FakeLlm()
    tts = FakeTts()
    storage = FakeStorage()
    service = VoiceSessionService(
        settings=settings,
        sessions=repo,
        events=events,
        vad=FakeVad(True),
        partial_stt=partial,
        final_stt=FakeFinalStt(),
        llm=llm,
        tts=tts,
        temp_storage=storage,
        logger=FakeLogger(),
    )
    return {
        "service": service,
        "repo": repo,
        "events": events,
        "partial": partial,
        "llm": llm,
        "tts": tts,
        "storage": storage,
    }


def frame(timestamp_ms: int, speech_byte: int = 1) -> AudioFrame:
    return AudioFrame(
        pcm=bytes([speech_byte, 0]) * 320,
        sample_rate=16000,
        channels=1,
        duration_ms=20,
        timestamp_ms=timestamp_ms,
    )


# Junior note: fakes keep orchestration tests fast and independent of Docker models.
