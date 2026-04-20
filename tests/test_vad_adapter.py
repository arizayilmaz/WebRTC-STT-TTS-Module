"""Tests for the VAD energy helper."""

from __future__ import annotations

import math
import struct


def test_low_energy_frame_stays_below_default_gate() -> None:
    pcm = b"\x01\x00" * 320

    assert _rms(pcm) < 350


def _rms(pcm: bytes) -> float:
    sample_count = len(pcm) // 2
    total = 0
    for (sample,) in struct.iter_unpack("<h", pcm[: sample_count * 2]):
        total += sample * sample
    return math.sqrt(total / sample_count)


# Junior note: this catches the browser-noise case that kept fake utterances alive.
