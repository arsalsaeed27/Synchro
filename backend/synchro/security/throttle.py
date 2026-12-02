"""Login throttling.

LIMITATION: counters live in this process's memory. They reset when the API restarts and are not
shared between several API processes; a real deployment would keep them in the database or Redis.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Hashable
from typing import Final

from synchro.errors import TooManyAttemptsError

MAX_TRACKED_KEYS: Final = 10_000


class LoginThrottle:
    """At most ``max_failures`` failed logins per key within ``window_sec``."""

    def __init__(
        self,
        max_failures: int,
        window_sec: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_failures
        self._window = window_sec
        self._clock = clock
        self._failures: dict[Hashable, deque[float]] = {}
        self._lock = threading.Lock()  # sync endpoints run on a thread pool

    def _recent(self, key: Hashable) -> deque[float]:
        times = self._failures.get(key, deque())
        limit = self._clock() - self._window
        while times and times[0] <= limit:
            times.popleft()
        if not times:
            self._failures.pop(key, None)
        return times

    def check(self, key: Hashable) -> None:
        """Raise TooManyAttemptsError (429) while the key is over the limit."""
        with self._lock:
            if len(self._recent(key)) >= self._max:
                raise TooManyAttemptsError(
                    f"Too many failed logins; wait up to {self._window} seconds"
                )

    def failed(self, key: Hashable) -> None:
        """Record a failed attempt."""
        with self._lock:
            times = self._recent(key)
            times.append(self._clock())
            self._failures[key] = times
            if len(self._failures) > MAX_TRACKED_KEYS:  # bound the memory an attacker can use
                self._failures.pop(next(iter(self._failures)))

    def succeeded(self, key: Hashable) -> None:
        """Forget the key's failures."""
        with self._lock:
            self._failures.pop(key, None)
