"""Keep access tokens out of the logs.

The live stream authenticates with ``?token=`` (browsers cannot set headers on a WebSocket), and
uvicorn logs request paths including the query string. This filter masks the value.
"""

from __future__ import annotations

import logging
import re
from typing import Final

_TOKEN: Final = re.compile(r"(token=)[^&\s\"']+")
LOGGERS: Final = ("uvicorn.access", "uvicorn.error", "uvicorn", "synchro")


def redact(value: object) -> object:
    """Mask token values in a string; other values are returned unchanged."""
    if isinstance(value, str):
        return _TOKEN.sub(r"\1***", value)
    return value


class RedactTokens(logging.Filter):
    """Rewrites a record's message and arguments before any handler sees them."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Always keeps the record."""
        record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) for a in record.args)
        return True


def install_redaction() -> None:
    """Attach the filter to the server's loggers (idempotent)."""
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTokens) for f in logger.filters):
            logger.addFilter(RedactTokens())
