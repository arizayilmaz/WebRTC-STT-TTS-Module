"""Outgoing WebRTC audio track fed by synthesized TTS chunks."""

from __future__ import annotations

import asyncio
import audioop
import fractions
import io
import wave

import av
from aiortc import AudioStreamTrack

from app.domain.transcripts import TtsChunk


class QueuedTtsAudioTrack(AudioStreamTrack):
    kind = "audio"

    def __init__(self, sample_rate: int, frame_duration_ms: int) -> None:
        super().__init__()
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._timestamp = 0
        self._samples_per_frame = int(sample_rate * frame_duration_ms / 1000)
        self._silence = b"\x00\x00" * self._samples_per_frame

    async def enqueue(self, chunk: TtsChunk) -> None:
        pcm = await asyncio.to_thread(_wav_to_pcm, chunk.wav_bytes, self.sample_rate)
        frame_bytes = self._samples_per_frame * 2
        for offset in range(0, len(pcm), frame_bytes):
            piece = pcm[offset : offset + frame_bytes]
            if len(piece) < frame_bytes:
                piece += b"\x00" * (frame_bytes - len(piece))
            await self._queue.put(piece)
        for _ in range(4):
            await self._queue.put(self._silence)

    async def clear(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()
            self._queue.task_done()

    async def recv(self) -> av.AudioFrame:
        await asyncio.sleep(self.frame_duration_ms / 1000)
        pcm = self._queue.get_nowait() if not self._queue.empty() else self._silence
        frame = av.AudioFrame(format="s16", layout="mono", samples=self._samples_per_frame)
        frame.planes[0].update(pcm)
        frame.sample_rate = self.sample_rate
        frame.pts = self._timestamp
        frame.time_base = fractions.Fraction(1, self.sample_rate)
        self._timestamp += self._samples_per_frame
        return frame


def _wav_to_pcm(wav_bytes: bytes, target_sample_rate: int) -> bytes:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("TTS WAV must be 16-bit mono")
        source_sample_rate = wav.getframerate()
        pcm = wav.readframes(wav.getnframes())
    if source_sample_rate == target_sample_rate:
        return pcm
    converted, _state = audioop.ratecv(pcm, 2, 1, source_sample_rate, target_sample_rate, None)
    return converted


# Junior note: WebRTC needs continuous audio, so silence is sent when no TTS is queued.
