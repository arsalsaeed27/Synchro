"""Run-id tagging for log lines.

The runner sets ``current_run_id`` for the duration of a run; ``RunIdFilter`` copies it onto every log
record, so lines logged by any module during a run (adapter, demand generator, …) carry the run id
without each module having to know it.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar

from synchro.ids import RunId

current_run_id: ContextVar[RunId | None] = ContextVar("current_run_id", default=None)

LOG_FORMAT = "%(asctime)s %(levelname)s [run %(run_id)s] %(name)s: %(message)s"


class RunIdFilter(logging.Filter):
    """Sets ``record.run_id`` from the context ("-" outside a run)."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Always keeps the record; only annotates it."""
        if not hasattr(record, "run_id"):
            run_id = current_run_id.get()
            record.run_id = "-" if run_id is None else run_id
        return True
