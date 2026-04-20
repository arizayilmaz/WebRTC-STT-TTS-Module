"""Piper TTS adapter that creates WAV chunks for playback."""

from __future__ import annotations

import asyncio
import uuid
import wave
from pathlib import Path

from app.domain.transcripts import TtsChunk
from app.infrastructure.settings import Settings


class PiperTtsAdapter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(self, text: str) -> TtsChunk:
        chunk_id = str(uuid.uuid4())
        if self.settings.mock_tts:
            wav_bytes = await asyncio.to_thread(_silence_wav, self.settings.audio_sample_rate, 300)
            return TtsChunk(id=chunk_id, text=text, wav_bytes=wav_bytes, sample_rate=self.settings.audio_sample_rate)

        output_path = Path(self.settings.temp_dir) / f"tts-{chunk_id}.wav"
        command = [
            self.settings.piper_binary,
            "--model",
            self.settings.piper_model_path,
            "--output_file",
            str(output_path),
            "--length_scale",
            str(self.settings.piper_length_scale),
            "--noise_scale",
            str(self.settings.piper_noise_scale),
            "--noise_w",
            str(self.settings.piper_noise_w),
        ]
        if self.settings.piper_config_path:
            command.extend(["--config", self.settings.piper_config_path])
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await process.communicate(text.encode("utf-8"))
        if process.returncode != 0:
            raise RuntimeError(f"piper failed: {stderr.decode(errors='ignore')}")
        wav_bytes = await asyncio.to_thread(output_path.read_bytes)
        return TtsChunk(id=chunk_id, text=text, wav_bytes=wav_bytes, sample_rate=self.settings.audio_sample_rate)


def _silence_wav(sample_rate: int, duration_ms: int) -> bytes:
    frames = int(sample_rate * duration_ms / 1000)
    pcm = b"\x00\x00" * frames
    import io

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(bytes(pcm))
    return buffer.getvalue()


# Junior note: mock TTS makes docker compose useful before large voice models are mounted.
