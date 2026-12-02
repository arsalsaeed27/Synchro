"""Looking at OS processes, for the "no leftover SUMO" tests."""

from __future__ import annotations

import csv
import os
import subprocess
import time
from collections.abc import Callable


def _rows(command: list[str]) -> list[list[str]]:
    out = subprocess.run(command, capture_output=True, text=True, check=False).stdout
    return list(csv.reader(out.splitlines()))


def sumo_pids() -> set[int]:
    """Ids of every running headless SUMO process."""
    if os.name == "nt":
        rows = _rows(["tasklist", "/FI", "IMAGENAME eq sumo.exe", "/FO", "CSV", "/NH"])
        return {int(r[1]) for r in rows if len(r) > 1 and r[0].lower() == "sumo.exe"}
    return {int(r[0]) for r in _rows(["pgrep", "-x", "sumo"]) if r}


def is_running(pid: int) -> bool:
    """Whether a process with this id exists."""
    if os.name == "nt":
        rows = _rows(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"])
        return any(len(r) > 1 and r[1] == str(pid) for r in rows)
    return (
        subprocess.run(["kill", "-0", str(pid)], capture_output=True, check=False).returncode == 0
    )


def until(condition: Callable[[], object], timeout: float = 30.0, what: str = "condition") -> None:
    """Poll until the condition holds or fail."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, f"timed out waiting for {what}"
        time.sleep(0.1)
