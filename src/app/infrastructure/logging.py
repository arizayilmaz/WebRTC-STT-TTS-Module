"""Small structured logger wrapper with JSON-like fields."""

from __future__ import annotations

import logging
from typing import Any


class StructuredLogger:
    def __init__(self, name: str = "voice-assistant") -> None:
        self._logger = logging.getLogger(name)

    def info(self, message: str, **fields: Any) -> None:
        self._logger.info("%s %s", message, fields)

    def warning(self, message: str, **fields: Any) -> None:
        self._logger.warning("%s %s", message, fields)

    def error(self, message: str, **fields: Any) -> None:
        self._logger.error("%s %s", message, fields)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    for noisy_logger in ("aiortc", "aioice"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)


# Junior note: this can later be replaced by structlog without changing application code.
