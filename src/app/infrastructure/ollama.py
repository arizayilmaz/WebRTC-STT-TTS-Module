"""Ollama streaming adapter using HTTP chunked responses."""

from __future__ import annotations

from collections.abc import AsyncIterator
import json

import httpx

from app.infrastructure.settings import Settings


class OllamaStreamingAdapter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def stream_reply(self, prompt: str) -> AsyncIterator[str]:
        if self.settings.mock_llm:
            for token in ["This ", "is ", "a ", "mock ", "streamed reply."]:
                yield token
            return

        payload = {
            "model": self.settings.ollama_model,
            "system": self.settings.ollama_system_prompt,
            "prompt": prompt,
            "stream": True,
        }
        timeout = httpx.Timeout(self.settings.ollama_request_timeout_seconds)
        async with httpx.AsyncClient(base_url=self.settings.ollama_base_url, timeout=timeout) as client:
            async with client.stream("POST", "/api/generate", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    item = json.loads(line)
                    if item.get("done"):
                        break
                    token = item.get("response", "")
                    if token:
                        yield token


# Junior note: Ollama sends newline-delimited JSON objects during streaming.
