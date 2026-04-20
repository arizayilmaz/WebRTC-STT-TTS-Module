"""whisper.cpp adapters for partial and final transcription."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.domain.transcripts import FinalTranscript, PartialTranscript, Utterance
from app.infrastructure.settings import Settings
from app.infrastructure.temp_audio import FileTempAudioStorage


class WhisperCppStreamingAdapter:
    def __init__(self, settings: Settings, storage: FileTempAudioStorage) -> None:
        self.settings = settings
        self.storage = storage

    async def transcribe_partial(self, pcm: bytes, sample_rate: int) -> PartialTranscript:
        if self.settings.mock_stt:
            seconds = max(len(pcm) / 2 / sample_rate, 0.0)
            return PartialTranscript(text=f"[partial audio {seconds:.1f}s]", confidence=None)
        limited = pcm[-int(sample_rate * 2 * self.settings.whisper_partial_max_ms / 1000) :]
        text = await _run_whisper(self.settings, self.storage, limited, sample_rate, "partial")
        return PartialTranscript(text=text, confidence=None)


class WhisperCppFinalTranscriptionAdapter:
    def __init__(self, settings: Settings, storage: FileTempAudioStorage) -> None:
        self.settings = settings
        self.storage = storage

    async def transcribe_final(self, utterance: Utterance) -> FinalTranscript:
        if self.settings.mock_stt:
            seconds = max(utterance.duration_ms / 1000, 0.0)
            return FinalTranscript(text=f"User spoke for {seconds:.1f} seconds.", confidence=None)
        text = await _run_whisper(
            self.settings,
            self.storage,
            utterance.pcm,
            utterance.sample_rate,
            f"final-{utterance.id}",
        )
        return FinalTranscript(text=text, confidence=None)


async def _run_whisper(
    settings: Settings,
    storage: FileTempAudioStorage,
    pcm: bytes,
    sample_rate: int,
    prefix: str,
) -> str:
    wav_path = await storage.write_wav(pcm, sample_rate, prefix)
    output_prefix = str(Path(wav_path).with_suffix(""))
    command = [
        settings.whisper_binary,
        "-m",
        settings.whisper_model_path,
        "-f",
        wav_path,
        "-otxt",
        "-of",
        output_prefix,
        "-nt",
    ]
    if settings.whisper_language != "auto":
        command.extend(["-l", settings.whisper_language])
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _stdout, stderr = await process.communicate()
    if process.returncode != 0:
        raise RuntimeError(f"whisper.cpp failed: {stderr.decode(errors='ignore')}")
    txt_path = Path(f"{output_prefix}.txt")
    if not txt_path.exists():
        return ""
    return (await asyncio.to_thread(txt_path.read_text, encoding="utf-8")).strip()


# Junior note: partial STT intentionally uses only the rolling tail; final STT uses the full utterance.
