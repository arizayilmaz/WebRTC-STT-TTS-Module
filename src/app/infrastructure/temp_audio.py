"""Temporary WAV storage for subprocess based STT and TTS tools."""

from __future__ import annotations

import asyncio
import shutil
import wave
from pathlib import Path


class FileTempAudioStorage:
    def __init__(self, root_dir: str) -> None:
        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    async def write_wav(self, pcm: bytes, sample_rate: int, prefix: str) -> str:
        path = self.root / f"{prefix}.wav"
        await asyncio.to_thread(self._write_wav_sync, path, pcm, sample_rate)
        return str(path)

    async def cleanup_session(self, session_id: str) -> None:
        session_dir = self.root / session_id
        if session_dir.exists():
            await asyncio.to_thread(shutil.rmtree, session_dir, True)

    @staticmethod
    def _write_wav_sync(path: Path, pcm: bytes, sample_rate: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)


# Junior note: subprocess tools usually want files, so storage is isolated here.
