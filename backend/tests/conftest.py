"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from synchro.config import Settings, get_settings
from synchro.repositories.database import Database
from tests.db import create_database, database_url, migrate, truncate_all


@pytest.fixture
def settings() -> Iterator[Settings]:
    """Fresh settings for one test; the cache is cleared before and after so overrides don't leak."""
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def test_database() -> Iterator[Database]:
    """The migrated test database, shared by the whole session."""
    url = database_url()
    create_database(url)
    migrate(url)
    database = Database(url)
    yield database
    database.dispose()


@pytest.fixture
def database(test_database: Database) -> Database:
    """The test database with every table empty: each test is isolated."""
    truncate_all(test_database)
    return test_database


@pytest.fixture
def db_session(database: Database) -> Iterator[Session]:
    """A session on the empty test database (closed, uncommitted work discarded, afterwards)."""
    session = database.new_session()
    try:
        yield session
    finally:
        session.close()
