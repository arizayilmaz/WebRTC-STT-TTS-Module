"""Domain enums describe stable business states shared across the app."""

from enum import StrEnum


class SessionState(StrEnum):
    IDLE = "IDLE"
    CONNECTING = "CONNECTING"
    READY = "READY"
    LISTENING = "LISTENING"
    SPEECH_DETECTED = "SPEECH_DETECTED"
    PARTIAL_TRANSCRIBING = "PARTIAL_TRANSCRIBING"
    FINALIZING_UTTERANCE = "FINALIZING_UTTERANCE"
    TRANSCRIBING_FINAL = "TRANSCRIBING_FINAL"
    GENERATING_REPLY = "GENERATING_REPLY"
    STREAMING_REPLY = "STREAMING_REPLY"
    SYNTHESIZING_TTS = "SYNTHESIZING_TTS"
    STREAMING_TTS = "STREAMING_TTS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


class VadState(StrEnum):
    SILENCE = "SILENCE"
    SPEECH = "SPEECH"


class EventType(StrEnum):
    SESSION_CREATED = "session_created"
    SESSION_READY = "session_ready"
    SESSION_STATE_CHANGED = "session_state_changed"
    VAD_STATE_CHANGED = "vad_state_changed"
    VAD_SPEECH_STARTED = "vad_speech_started"
    VAD_SPEECH_ENDED = "vad_speech_ended"
    INPUT_IDLE_TIMEOUT = "input_idle_timeout"
    PARTIAL_TRANSCRIPT = "partial_transcript"
    FINAL_TRANSCRIPT = "final_transcript"
    LLM_CHUNK = "llm_chunk"
    LLM_COMPLETED = "llm_completed"
    TTS_CHUNK_READY = "tts_chunk_ready"
    TTS_PLAYBACK_STARTED = "tts_playback_started"
    TTS_PLAYBACK_COMPLETED = "tts_playback_completed"
    INTERRUPTION_ACK = "interruption_ack"
    SESSION_CLOSED = "session_closed"
    ERROR = "error"


# Junior note: StrEnum values serialize cleanly to JSON without extra conversion code.
