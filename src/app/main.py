"""Application entrypoint and dependency wiring."""

from __future__ import annotations

import pathlib

from fastapi import FastAPI

from app.application.session_service import VoiceSessionService
from app.infrastructure.event_stream import ClientEventStreamAdapter
from app.infrastructure.logging import StructuredLogger, configure_logging
from app.infrastructure.ollama import OllamaStreamingAdapter
from app.infrastructure.repository import InMemorySessionRepository
from app.infrastructure.settings import get_settings
from app.infrastructure.stt_whisper import (
    WhisperCppFinalTranscriptionAdapter,
    WhisperCppStreamingAdapter,
)
from app.infrastructure.temp_audio import FileTempAudioStorage
from app.infrastructure.tts_piper import PiperTtsAdapter
from app.infrastructure.vad import WebRtcVadAdapter
from app.infrastructure.webrtc import WebRtcTransportAdapter
from app.presentation.api import create_router, mount_demo


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    pathlib.Path(settings.temp_dir).mkdir(parents=True, exist_ok=True)

    sessions = InMemorySessionRepository()
    events = ClientEventStreamAdapter()
    storage = FileTempAudioStorage(settings.temp_dir)
    logger = StructuredLogger()

    service = VoiceSessionService(
        settings=settings,
        sessions=sessions,
        events=events,
        vad=WebRtcVadAdapter(settings.vad_mode, settings.vad_min_rms),
        partial_stt=WhisperCppStreamingAdapter(settings, storage),
        final_stt=WhisperCppFinalTranscriptionAdapter(settings, storage),
        llm=OllamaStreamingAdapter(settings),
        tts=PiperTtsAdapter(settings),
        temp_storage=storage,
        logger=logger,
    )
    webrtc = WebRtcTransportAdapter(settings=settings, service=service, events=events)

    app = FastAPI(title="WebRTC STT TTS Voice Assistant", version="0.1.0")
    app.include_router(create_router(sessions=sessions, webrtc=webrtc))
    mount_demo(app)
    app.state.settings = settings
    app.state.service = service
    app.state.webrtc = webrtc
    return app


app = create_app()


# Junior note: uvicorn imports app.main:app from this file in Docker.
