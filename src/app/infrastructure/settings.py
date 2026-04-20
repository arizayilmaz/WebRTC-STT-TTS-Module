"""Environment based settings for the whole service."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"
    temp_dir: str = "/tmp/voice-assistant"

    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "llama3.2:3b"
    ollama_request_timeout_seconds: int = 120
    ollama_system_prompt: str = (
        "Sen Turkce konusan yardimci bir ses asistanisin. "
        "Kullanicinin son transcript metnine kisa, net ve sadece Turkce cevap ver. "
        "Transcript disinda ses suresi, teknik veri veya baska dil hakkinda tahmin yapma."
    )

    whisper_binary: str = "/opt/whisper.cpp/build/bin/whisper-cli"
    whisper_model_path: str = "/models/whisper/ggml-small.bin"
    whisper_language: str = "tr"
    whisper_partial_max_ms: int = 4000

    piper_binary: str = "piper"
    piper_model_path: str = "/models/piper/tr_TR-dfki-medium.onnx"
    piper_config_path: str | None = None
    piper_length_scale: float = 0.9
    piper_noise_scale: float = 0.667
    piper_noise_w: float = 0.8

    audio_sample_rate: int = 16000
    audio_channels: int = 1
    audio_frame_duration_ms: int = 20

    vad_mode: int = Field(default=3, ge=0, le=3)
    vad_min_rms: int = 1600
    speech_start_min_ms: int = 240
    silence_timeout_ms: int = 5000
    no_speech_input_timeout_ms: int = 5000
    min_speech_ms: int = 300
    max_utterance_seconds: int = 20
    partial_transcription_interval_ms: int = 800
    pre_speech_padding_ms: int = 300
    input_ignore_after_finalize_ms: int = 1000
    reply_barge_in_min_ms: int = 700

    tts_min_words: int = 4
    tts_max_chars: int = 220
    tts_chunk_timeout_ms: int = 1200

    mock_stt: bool = True
    mock_tts: bool = True
    mock_llm: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Junior note: changing behavior should usually mean changing env, not editing code.
