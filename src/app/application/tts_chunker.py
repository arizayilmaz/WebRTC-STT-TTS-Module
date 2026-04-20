"""Phrase chunking turns streamed LLM text into sensible TTS work units."""

from __future__ import annotations

import time


class ReplyTextChunker:
    def __init__(self, min_words: int, max_chars: int, timeout_ms: int) -> None:
        self.min_words = min_words
        self.max_chars = max_chars
        self.timeout_ms = timeout_ms
        self._buffer = ""
        self._last_flush = time.monotonic()

    def push(self, text: str) -> list[str]:
        self._buffer += text
        chunks: list[str] = []
        while True:
            split_at = self._find_split_index()
            if split_at is None:
                break
            candidate = self._buffer[:split_at].strip()
            self._buffer = self._buffer[split_at:].lstrip()
            if self._is_meaningful(candidate):
                chunks.append(candidate)
                self._last_flush = time.monotonic()
        if len(self._buffer) >= self.max_chars or self._timed_out():
            candidate = self._buffer.strip()
            if self._is_meaningful(candidate):
                chunks.append(candidate)
                self._buffer = ""
                self._last_flush = time.monotonic()
        return chunks

    def flush(self) -> list[str]:
        candidate = self._buffer.strip()
        self._buffer = ""
        return [candidate] if self._is_meaningful(candidate) else []

    def _find_split_index(self) -> int | None:
        punctuation = [".", "?", "!", ";"]
        indices = [self._buffer.find(mark) for mark in punctuation if self._buffer.find(mark) >= 0]
        comma_index = self._buffer.find(",")
        if comma_index >= 60:
            indices.append(comma_index)
        if not indices:
            return None
        return min(indices) + 1

    def _is_meaningful(self, text: str) -> bool:
        return len(text.split()) >= self.min_words

    def _timed_out(self) -> bool:
        return (time.monotonic() - self._last_flush) * 1000 >= self.timeout_ms


# Junior note: chunking prevents Piper from speaking tiny fragments like "and" or "the".
