"""webrtcvad adapter that validates PCM frame size before detection."""

from __future__ import annotations

import math
import struct

import webrtcvad

from app.domain.audio import AudioFrame


class WebRtcVadAdapter:
    def __init__(self, mode: int, min_rms: int) -> None:
        self._vad = webrtcvad.Vad(mode)
        self._min_rms = min_rms

    def is_speech(self, frame: AudioFrame) -> bool:
        frame.validate()
        if _rms(frame.pcm) < self._min_rms:
            return False
        return self._vad.is_speech(frame.pcm, frame.sample_rate)


def _rms(pcm: bytes) -> float:
    if not pcm:
        return 0.0
    sample_count = len(pcm) // 2
    if sample_count == 0:
        return 0.0
    total = 0
    for (sample,) in struct.iter_unpack("<h", pcm[: sample_count * 2]):
        total += sample * sample
    return math.sqrt(total / sample_count)


# Junior note: VAD expects 16-bit mono PCM and only 10/20/30 ms frames.
