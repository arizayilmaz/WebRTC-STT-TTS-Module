"""VoiceSession owns mutable state for one browser/mobile WebRTC connection."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.domain.audio import AudioBuffer
from app.domain.enums import SessionState, VadState


@dataclass
class VoiceSession:
    id: str
    sample_rate: int
    pre_speech_buffer: AudioBuffer
    utterance_buffer: AudioBuffer
    state: SessionState = SessionState.IDLE
    vad_state: VadState = VadState.SILENCE
    sequence_no: int = 0
    pipeline_tasks: set[asyncio.Task[object]] = field(default_factory=set)
    transport_tasks: set[asyncio.Task[object]] = field(default_factory=set)
    partial_transcription_task: asyncio.Task[object] | None = None
    is_closed: bool = False
    last_partial_at_ms: int = 0
    first_audio_at_ms: int | None = None
    input_idle_notified: bool = False
    speech_started_at_ms: int | None = None
    last_speech_at_ms: int | None = None
    active_speech_ms: int = 0
    pending_speech_ms: int = 0
    ignore_audio_until_ms: int = 0
    reply_barge_in_started_at_ms: int | None = None
    reply_barge_in_speech_ms: int = 0

    def next_sequence(self) -> int:
        self.sequence_no += 1
        return self.sequence_no

    def register_pipeline_task(self, task: asyncio.Task[object]) -> None:
        self.pipeline_tasks.add(task)
        task.add_done_callback(self.pipeline_tasks.discard)

    def register_transport_task(self, task: asyncio.Task[object]) -> None:
        self.transport_tasks.add(task)
        task.add_done_callback(self.transport_tasks.discard)


# Junior note: session state is in-memory for the MVP; swap the repository later if needed.
