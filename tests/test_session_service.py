"""Tests for voice session orchestration and event ordering."""

from __future__ import annotations

import asyncio
import contextlib

import pytest

from app.domain.audio import AudioFrame
from app.domain.enums import EventType, SessionState, VadState


async def test_partial_transcript_scheduling(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    partial = service_parts["partial"]

    session = await service.create_session()
    await service.mark_ready(session.id)

    for timestamp in [0, 20, 40, 60, 80]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp))
    assert partial.calls == 0

    await service.consume_incoming_audio_frame(session.id, _frame(120))
    await asyncio.sleep(0)
    assert partial.calls == 1


async def test_vad_silence_finalizes_utterance(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    service.vad.speech = True
    session = await service.create_session()
    await service.mark_ready(session.id)

    for timestamp in [0, 20, 40, 60]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp))
    service.vad.speech = False
    for timestamp in [80, 120, 180]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp, 0))

    await _drain_session_tasks(session)
    event_types = [event.event_type for event in events.items]
    assert EventType.VAD_SPEECH_STARTED in event_types
    assert EventType.VAD_SPEECH_ENDED in event_types
    assert EventType.FINAL_TRANSCRIPT in event_types
    assert EventType.LLM_COMPLETED in event_types
    assert session.state == SessionState.LISTENING


async def test_short_false_positive_does_not_finalize_reply(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    service.vad.speech = True
    session = await service.create_session()
    await service.mark_ready(session.id)

    await service.consume_incoming_audio_frame(session.id, _frame(0))
    service.vad.speech = False
    for timestamp in [20, 140]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp, 0))

    event_types = [event.event_type for event in events.items]
    assert EventType.FINAL_TRANSCRIPT not in event_types
    assert session.vad_state == VadState.SILENCE


async def test_no_speech_input_timeout_emits_idle_event(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    service.vad.speech = False
    service.settings.no_speech_input_timeout_ms = 100
    session = await service.create_session()
    await service.mark_ready(session.id)

    for timestamp in [0, 20, 40, 80, 120]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp, 0))

    assert [event.event_type for event in events.items].count(EventType.INPUT_IDLE_TIMEOUT) == 1
    assert session.state == SessionState.LISTENING


async def test_invalid_audio_frame_emits_error(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    bad = AudioFrame(pcm=b"", sample_rate=16000, channels=1, duration_ms=20, timestamp_ms=0)
    await service.consume_incoming_audio_frame(session.id, bad)

    assert events.items[-1].event_type == EventType.ERROR
    assert session.state == SessionState.ERROR


async def test_interruption_cancels_registered_tasks(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    task = asyncio.create_task(asyncio.sleep(10))
    transport_task = asyncio.create_task(asyncio.sleep(10))
    session.register_pipeline_task(task)
    session.register_transport_task(transport_task)
    await service.interrupt_current_reply(session.id)

    assert task.cancelled()
    assert not transport_task.cancelled()
    transport_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await transport_task
    assert not session.pipeline_tasks
    assert session.state == SessionState.LISTENING


async def test_stop_current_turn_finalizes_active_speech(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    for timestamp in [0, 20, 40, 60]:
        await service.consume_incoming_audio_frame(session.id, _frame(timestamp))

    await service.stop_current_turn(session.id)
    await _drain_session_tasks(session)

    event_types = [event.event_type for event in events.items]
    assert EventType.VAD_SPEECH_ENDED in event_types
    assert EventType.FINAL_TRANSCRIPT in event_types
    assert EventType.LLM_COMPLETED in event_types
    assert session.is_closed is False


async def test_stop_current_turn_without_speech_keeps_session_open(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    await service.stop_current_turn(session.id)

    event_types = [event.event_type for event in events.items]
    assert EventType.FINAL_TRANSCRIPT not in event_types
    assert EventType.INTERRUPTION_ACK not in event_types
    assert session.state == SessionState.LISTENING
    assert session.is_closed is False


async def test_short_noise_does_not_interrupt_reply_state(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    session = await service.create_session()
    await service.mark_ready(session.id)
    session.state = SessionState.STREAMING_REPLY

    await service.consume_incoming_audio_frame(session.id, _frame(1000))

    assert session.state == SessionState.STREAMING_REPLY
    assert not session.pipeline_tasks


async def test_event_sequence_numbers_are_ordered(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    sequence_numbers = [event.sequence_no for event in events.items]
    assert sequence_numbers == sorted(sequence_numbers)
    assert len(sequence_numbers) == len(set(sequence_numbers))


async def test_close_session_cleans_resources(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    repo = service_parts["repo"]
    storage = service_parts["storage"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    await service.close_session(session.id)

    assert await repo.get(session.id) is None
    assert storage.cleaned == [session.id]


async def test_ollama_stream_orchestration_produces_llm_chunks(service_parts: dict[str, object]) -> None:
    service = service_parts["service"]
    events = service_parts["events"]
    session = await service.create_session()
    await service.mark_ready(session.id)

    await service._stream_reply_and_tts(session, "hello")

    llm_chunks = [event for event in events.items if event.event_type == EventType.LLM_CHUNK]
    assert [event.payload["text"] for event in llm_chunks] == ["Hello ", "there. ", "How ", "can I help?"]


def _frame(timestamp_ms: int, speech_byte: int = 1) -> AudioFrame:
    return AudioFrame(
        pcm=bytes([speech_byte, 0]) * 320,
        sample_rate=16000,
        channels=1,
        duration_ms=20,
        timestamp_ms=timestamp_ms,
    )


async def _drain_session_tasks(session: object) -> None:
    tasks = list(session.pipeline_tasks)
    if tasks:
        await asyncio.gather(*tasks)


# Junior note: these tests target use cases, not FastAPI route plumbing.
