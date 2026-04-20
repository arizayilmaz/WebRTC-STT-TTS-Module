"""Main voice orchestration use cases live here, away from FastAPI controllers."""

from __future__ import annotations

import asyncio
import contextlib
import re
import uuid

from app.application.ports import (
    AudioOutput,
    EventPublisher,
    FinalTranscriber,
    LlmStreamer,
    Logger,
    PartialTranscriber,
    SessionRepository,
    TempAudioStorage,
    TtsSynthesizer,
    VoiceActivityDetector,
)
from app.application.tts_chunker import ReplyTextChunker
from app.domain.audio import AudioBuffer, AudioFrame
from app.domain.enums import EventType, SessionState, VadState
from app.domain.events import ClientEvent
from app.domain.session import VoiceSession
from app.domain.transcripts import Utterance
from app.infrastructure.settings import Settings


class VoiceSessionService:
    def __init__(
        self,
        settings: Settings,
        sessions: SessionRepository,
        events: EventPublisher,
        vad: VoiceActivityDetector,
        partial_stt: PartialTranscriber,
        final_stt: FinalTranscriber,
        llm: LlmStreamer,
        tts: TtsSynthesizer,
        temp_storage: TempAudioStorage,
        logger: Logger,
    ) -> None:
        self.settings = settings
        self.sessions = sessions
        self.events = events
        self.vad = vad
        self.partial_stt = partial_stt
        self.final_stt = final_stt
        self.llm = llm
        self.tts = tts
        self.temp_storage = temp_storage
        self.logger = logger
        self.audio_outputs: dict[str, AudioOutput] = {}

    async def create_session(self) -> VoiceSession:
        session_id = str(uuid.uuid4())
        session = VoiceSession(
            id=session_id,
            sample_rate=self.settings.audio_sample_rate,
            pre_speech_buffer=AudioBuffer(self.settings.pre_speech_padding_ms),
            utterance_buffer=AudioBuffer(self.settings.max_utterance_seconds * 1000),
            state=SessionState.CONNECTING,
        )
        await self.sessions.add(session)
        await self._publish(session, EventType.SESSION_CREATED, {"state": session.state.value})
        return session

    async def mark_ready(self, session_id: str, audio_output: AudioOutput | None = None) -> None:
        session = await self._require_session(session_id)
        if audio_output is not None:
            self.audio_outputs[session_id] = audio_output
        await self._set_state(session, SessionState.READY)
        await self._set_state(session, SessionState.LISTENING)
        await self._publish(session, EventType.SESSION_READY, {})

    async def consume_incoming_audio_frame(self, session_id: str, frame: AudioFrame) -> None:
        session = await self._require_session(session_id)
        if session.is_closed:
            return
        try:
            frame.validate()
        except ValueError as exc:
            await self._error(session, str(exc))
            return

        if frame.timestamp_ms < session.ignore_audio_until_ms:
            return
        if session.first_audio_at_ms is None:
            session.first_audio_at_ms = frame.timestamp_ms

        is_speech = self.vad.is_speech(frame)
        if is_speech:
            session.input_idle_notified = False
            if await self._buffer_until_speech_start_is_confirmed(session, frame):
                return
            await self._handle_speech_frame(session, frame)
        else:
            session.pending_speech_ms = 0
            await self._handle_silence_frame(session, frame)

        if session.utterance_buffer.duration_ms >= self.settings.max_utterance_seconds * 1000:
            await self._finalize_utterance(session, reason="max_duration")

    async def interrupt_current_reply(self, session_id: str) -> None:
        session = await self._require_session(session_id)
        await self._cancel_pipeline_tasks(session)
        audio_output = self.audio_outputs.get(session_id)
        if audio_output:
            await audio_output.clear()
        await self._set_state(session, SessionState.LISTENING)
        await self._publish(session, EventType.INTERRUPTION_ACK, {})

    async def stop_current_turn(self, session_id: str) -> None:
        session = await self._require_session(session_id)
        if session.state in {
            SessionState.FINALIZING_UTTERANCE,
            SessionState.TRANSCRIBING_FINAL,
            SessionState.GENERATING_REPLY,
            SessionState.STREAMING_REPLY,
            SessionState.SYNTHESIZING_TTS,
            SessionState.STREAMING_TTS,
        }:
            self.logger.info("stop ignored while turn is already processing", session_id=session.id)
            return
        if session.utterance_buffer.duration_ms > 0 and session.active_speech_ms > 0:
            self.logger.info("manual turn stop requested", session_id=session.id)
            await self._finalize_utterance(session, reason="manual_stop", force=True)
            return
        self.logger.info("stop ignored because there is no active utterance", session_id=session.id)
        await self._set_state(session, SessionState.LISTENING)

    async def close_session(self, session_id: str) -> None:
        session = await self._require_session(session_id)
        session.is_closed = True
        await self._cancel_pipeline_tasks(session)
        await self._cancel_transport_tasks(session)
        audio_output = self.audio_outputs.pop(session_id, None)
        if audio_output:
            await audio_output.clear()
        await self.temp_storage.cleanup_session(session_id)
        await self._set_state(session, SessionState.CANCELLED)
        await self._publish(session, EventType.SESSION_CLOSED, {})
        await self.sessions.remove(session_id)

    async def _handle_speech_frame(self, session: VoiceSession, frame: AudioFrame) -> None:
        if session.state in {
            SessionState.GENERATING_REPLY,
            SessionState.STREAMING_REPLY,
            SessionState.SYNTHESIZING_TTS,
            SessionState.STREAMING_TTS,
        }:
            should_interrupt = await self._should_interrupt_reply_for_barge_in(session, frame)
            if not should_interrupt:
                return
            await self.interrupt_current_reply(session.id)

        if session.vad_state is VadState.SILENCE:
            session.utterance_buffer.clear()
            session.utterance_buffer.extend_from(session.pre_speech_buffer)
            session.speech_started_at_ms = frame.timestamp_ms
            session.active_speech_ms = 0
            self.logger.info("speech started", session_id=session.id, timestamp_ms=frame.timestamp_ms)
            await self._set_vad_state(session, VadState.SPEECH)
            await self._set_state(session, SessionState.SPEECH_DETECTED)
            await self._publish(session, EventType.VAD_SPEECH_STARTED, {})

        session.last_speech_at_ms = frame.timestamp_ms
        session.active_speech_ms += frame.duration_ms
        session.utterance_buffer.append(frame)
        await self._maybe_partial_transcribe(session, frame.timestamp_ms)

    async def _buffer_until_speech_start_is_confirmed(
        self,
        session: VoiceSession,
        frame: AudioFrame,
    ) -> bool:
        if session.vad_state is not VadState.SILENCE:
            return False
        if session.state in {
            SessionState.GENERATING_REPLY,
            SessionState.STREAMING_REPLY,
            SessionState.SYNTHESIZING_TTS,
            SessionState.STREAMING_TTS,
        }:
            return False

        session.pending_speech_ms += frame.duration_ms
        session.pre_speech_buffer.append(frame)
        if session.pending_speech_ms < self.settings.speech_start_min_ms:
            return True

        session.pending_speech_ms = 0
        return False

    async def _handle_silence_frame(self, session: VoiceSession, frame: AudioFrame) -> None:
        session.pre_speech_buffer.append(frame)
        session.reply_barge_in_started_at_ms = None
        session.reply_barge_in_speech_ms = 0
        if session.vad_state is VadState.SILENCE:
            await self._maybe_notify_input_idle_timeout(session, frame)
            return

        session.utterance_buffer.append(frame)
        last_speech = (
            session.last_speech_at_ms
            if session.last_speech_at_ms is not None
            else frame.timestamp_ms
        )
        silence_ms = frame.timestamp_ms - last_speech
        if silence_ms >= self.settings.silence_timeout_ms:
            await self._finalize_utterance(session, reason="silence_timeout")

    async def _maybe_notify_input_idle_timeout(
        self,
        session: VoiceSession,
        frame: AudioFrame,
    ) -> None:
        if session.input_idle_notified:
            return
        if session.first_audio_at_ms is None:
            return
        if session.utterance_buffer.duration_ms > 0 or session.active_speech_ms > 0:
            return
        idle_ms = frame.timestamp_ms - session.first_audio_at_ms
        if idle_ms < self.settings.no_speech_input_timeout_ms:
            return

        session.input_idle_notified = True
        self.logger.info("input idle timeout without speech", session_id=session.id, idle_ms=idle_ms)
        await self._publish(
            session,
            EventType.INPUT_IDLE_TIMEOUT,
            {
                "idle_ms": idle_ms,
                "message": "Konusma algilanmadi. Mikrofon otomatik duraklatildi.",
            },
        )

    async def _maybe_partial_transcribe(self, session: VoiceSession, now_ms: int) -> None:
        elapsed = now_ms - session.last_partial_at_ms
        if elapsed < self.settings.partial_transcription_interval_ms:
            return
        if session.utterance_buffer.duration_ms < self.settings.min_speech_ms:
            return
        if session.partial_transcription_task is not None and not session.partial_transcription_task.done():
            return

        session.last_partial_at_ms = now_ms
        pcm = session.utterance_buffer.pcm_bytes()
        sample_rate = session.sample_rate
        task = asyncio.create_task(self._run_partial_transcription(session, pcm, sample_rate))
        session.partial_transcription_task = task
        session.register_pipeline_task(task)

    async def _run_partial_transcription(
        self,
        session: VoiceSession,
        pcm: bytes,
        sample_rate: int,
    ) -> None:
        await self._set_state(session, SessionState.PARTIAL_TRANSCRIBING)
        self.logger.info(
            "partial transcription started",
            session_id=session.id,
            duration_ms=int(len(pcm) / 2 / sample_rate * 1000),
        )
        try:
            transcript = await self.partial_stt.transcribe_partial(pcm, sample_rate)
            if session.is_closed or session.vad_state is not VadState.SPEECH:
                return
            await self._publish(
                session,
                EventType.PARTIAL_TRANSCRIPT,
                {"text": transcript.text, "confidence": transcript.confidence},
            )
            await self._set_state(session, SessionState.SPEECH_DETECTED)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.logger.warning("partial transcription failed", session_id=session.id, error=str(exc))
        finally:
            if session.partial_transcription_task is asyncio.current_task():
                session.partial_transcription_task = None

    async def _finalize_utterance(self, session: VoiceSession, reason: str, force: bool = False) -> None:
        duration_ms = session.utterance_buffer.duration_ms
        if not force and session.active_speech_ms < self.settings.min_speech_ms:
            self.logger.info(
                "speech ignored as too short",
                session_id=session.id,
                active_speech_ms=session.active_speech_ms,
            )
            session.utterance_buffer.clear()
            session.active_speech_ms = 0
            session.pending_speech_ms = 0
            session.first_audio_at_ms = None
            session.input_idle_notified = False
            await self._set_vad_state(session, VadState.SILENCE)
            await self._set_state(session, SessionState.LISTENING)
            return

        if session.partial_transcription_task is not None and not session.partial_transcription_task.done():
            session.partial_transcription_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await session.partial_transcription_task
            session.partial_transcription_task = None

        await self._set_state(session, SessionState.FINALIZING_UTTERANCE)
        self.logger.info(
            "utterance finalized",
            session_id=session.id,
            reason=reason,
            duration_ms=duration_ms,
            active_speech_ms=session.active_speech_ms,
        )
        await self._set_vad_state(session, VadState.SILENCE)
        await self._publish(session, EventType.VAD_SPEECH_ENDED, {"reason": reason})

        utterance = Utterance(
            id=str(uuid.uuid4()),
            pcm=session.utterance_buffer.pcm_bytes(),
            sample_rate=session.sample_rate,
            duration_ms=duration_ms,
        )
        session.utterance_buffer.clear()
        session.pre_speech_buffer.clear()
        session.active_speech_ms = 0
        session.pending_speech_ms = 0
        session.first_audio_at_ms = None
        session.input_idle_notified = False
        session.ignore_audio_until_ms = (
            (session.last_speech_at_ms or 0) + self.settings.input_ignore_after_finalize_ms
        )
        session.reply_barge_in_started_at_ms = None
        session.reply_barge_in_speech_ms = 0

        task = asyncio.create_task(self._transcribe_and_reply(session, utterance))
        session.register_pipeline_task(task)

    async def _should_interrupt_reply_for_barge_in(
        self,
        session: VoiceSession,
        frame: AudioFrame,
    ) -> bool:
        if session.reply_barge_in_started_at_ms is None:
            session.reply_barge_in_started_at_ms = frame.timestamp_ms
            session.reply_barge_in_speech_ms = 0

        session.reply_barge_in_speech_ms += frame.duration_ms
        if session.reply_barge_in_speech_ms < self.settings.reply_barge_in_min_ms:
            return False

        self.logger.info(
            "reply interrupted by user barge-in",
            session_id=session.id,
            speech_ms=session.reply_barge_in_speech_ms,
        )
        session.reply_barge_in_started_at_ms = None
        session.reply_barge_in_speech_ms = 0
        return True

    async def _transcribe_and_reply(self, session: VoiceSession, utterance: Utterance) -> None:
        try:
            await self._set_state(session, SessionState.TRANSCRIBING_FINAL)
            self.logger.info(
                "final transcription started",
                session_id=session.id,
                utterance_id=utterance.id,
                duration_ms=utterance.duration_ms,
            )
            final = await self.final_stt.transcribe_final(utterance)
            self.logger.info(
                "final transcription completed",
                session_id=session.id,
                text=final.text,
            )
            await self._publish(
                session,
                EventType.FINAL_TRANSCRIPT,
                {
                    "text": final.text,
                    "confidence": final.confidence,
                    "ignored": _looks_like_non_speech_caption(final.text),
                },
            )
            if not final.text.strip():
                await self._set_state(session, SessionState.LISTENING)
                return
            if _looks_like_non_speech_caption(final.text):
                self.logger.info(
                    "final transcript ignored as non-speech caption",
                    session_id=session.id,
                    text=final.text,
                )
                await self._publish(
                    session,
                    EventType.ERROR,
                    {
                        "message": "Whisper konusma yerine arka plan sesi algiladi. Mikrofon cihazini ve ses seviyesini kontrol et.",
                    },
                )
                await self._set_state(session, SessionState.LISTENING)
                return
            await self._stream_reply_and_tts(session, final.text)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.logger.error("reply pipeline failed", session_id=session.id, error=str(exc))
            await self._error(session, str(exc))

    async def _stream_reply_and_tts(self, session: VoiceSession, prompt: str) -> None:
        await self._set_state(session, SessionState.GENERATING_REPLY)
        self.logger.info("llm streaming started", session_id=session.id, prompt=prompt)
        chunker = ReplyTextChunker(
            min_words=self.settings.tts_min_words,
            max_chars=self.settings.tts_max_chars,
            timeout_ms=self.settings.tts_chunk_timeout_ms,
        )
        tts_queue: asyncio.Queue[str | None] = asyncio.Queue()
        tts_worker = asyncio.create_task(self._run_tts_queue(session, tts_queue))
        session.register_pipeline_task(tts_worker)
        full_reply: list[str] = []
        try:
            await self._set_state(session, SessionState.STREAMING_REPLY)
            async for token in self.llm.stream_reply(prompt):
                full_reply.append(token)
                await self._publish(session, EventType.LLM_CHUNK, {"text": token})
                for phrase in chunker.push(token):
                    await tts_queue.put(phrase)

            for phrase in chunker.flush():
                await tts_queue.put(phrase)

            reply_text = "".join(full_reply)
            self.logger.info("llm streaming completed", session_id=session.id, chars=len(reply_text))
            await self._publish(session, EventType.LLM_COMPLETED, {"text": reply_text})
            await tts_queue.put(None)
            await tts_worker
            await self._set_state(session, SessionState.COMPLETED)
            await self._set_state(session, SessionState.LISTENING)
        except asyncio.CancelledError:
            tts_worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await tts_worker
            raise

    async def _run_tts_queue(
        self,
        session: VoiceSession,
        tts_queue: asyncio.Queue[str | None],
    ) -> None:
        while True:
            phrase = await tts_queue.get()
            if phrase is None:
                return
            await self._synthesize_and_enqueue(session, phrase)

    async def _synthesize_and_enqueue(self, session: VoiceSession, text: str) -> None:
        await self._set_state(session, SessionState.SYNTHESIZING_TTS)
        chunk = await self.tts.synthesize(text)
        await self._publish(
            session,
            EventType.TTS_CHUNK_READY,
            {"chunk_id": chunk.id, "text": chunk.text, "bytes": len(chunk.wav_bytes)},
        )
        audio_output = self.audio_outputs.get(session.id)
        if audio_output:
            await self._set_state(session, SessionState.STREAMING_TTS)
            await audio_output.enqueue(chunk)

    async def _set_state(self, session: VoiceSession, state: SessionState) -> None:
        if session.state == state:
            return
        session.state = state
        await self._publish(session, EventType.SESSION_STATE_CHANGED, {"state": state.value})

    async def _set_vad_state(self, session: VoiceSession, state: VadState) -> None:
        if session.vad_state == state:
            return
        session.vad_state = state
        await self._publish(session, EventType.VAD_STATE_CHANGED, {"state": state.value})

    async def _publish(self, session: VoiceSession, event_type: EventType, payload: dict[str, object]) -> None:
        await self.events.publish(
            ClientEvent(
                event_type=event_type,
                session_id=session.id,
                sequence_no=session.next_sequence(),
                payload=payload,
            )
        )

    async def _error(self, session: VoiceSession, message: str) -> None:
        await self._set_state(session, SessionState.ERROR)
        await self._publish(session, EventType.ERROR, {"message": message})

    async def _cancel_pipeline_tasks(self, session: VoiceSession) -> None:
        tasks = list(session.pipeline_tasks)
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        session.pipeline_tasks.clear()

    async def _cancel_transport_tasks(self, session: VoiceSession) -> None:
        tasks = list(session.transport_tasks)
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        session.transport_tasks.clear()

    async def _require_session(self, session_id: str) -> VoiceSession:
        session = await self.sessions.get(session_id)
        if session is None:
            raise KeyError(f"session not found: {session_id}")
        return session


def _looks_like_non_speech_caption(text: str) -> bool:
    normalized = text.strip()
    if not normalized:
        return False
    lines = [line.strip() for line in normalized.splitlines() if line.strip()]
    if not lines:
        return False
    caption_pattern = re.compile(r"^[\[(（][^\])）]{1,80}[\])）][.!?。]*$")
    return all(caption_pattern.match(line) for line in lines)


# Junior note: FastAPI only calls this service; business flow should stay here.
