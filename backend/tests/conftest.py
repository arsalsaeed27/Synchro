"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from synchro.config import Settings, get_settings


@pytest.fixture
def settings() -> Iterator[Settings]:
    """Fresh settings for one test; the cache is cleared before and after so overrides don't leak."""
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()
