"""Test database helpers: a separate PostgreSQL database in the same server, never SQLite.

URL: ``TEST_DATABASE_URL`` if set, otherwise ``DATABASE_URL`` with the database name replaced by
``synchro_test``. Everything here refuses to touch a database whose name does not end in ``_test``.
"""

from __future__ import annotations

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import URL

from synchro.config import BACKEND_DIR, Settings
from synchro.domain.entities import Base
from synchro.repositories.database import Database

TEST_DB_NAME = "synchro_test"


def database_url(name: str = TEST_DB_NAME) -> str:
    """URL of a throw-away database on the configured server."""
    base = os.environ.get("TEST_DATABASE_URL") or Settings().database_url
    url: URL = make_url(base).set(database=name)
    return url.render_as_string(hide_password=False)


def _guard(url: str) -> URL:
    parsed = make_url(url)
    if not (parsed.database or "").endswith("_test"):
        raise RuntimeError(f"refusing to modify database {parsed.database!r}: not a *_test one")
    return parsed


def create_database(url: str, *, fresh: bool = False) -> None:
    """Create the database if it does not exist (drop it first when ``fresh``)."""
    parsed = _guard(url)
    admin = create_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            if fresh:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{parsed.database}" WITH (FORCE)'))
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": parsed.database}
            )
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    finally:
        admin.dispose()


def alembic_config(url: str) -> Config:
    """Alembic configuration pointing at ``url``."""
    _guard(url)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


def migrate(url: str) -> None:
    """Bring the database to head."""
    command.upgrade(alembic_config(url), "head")


def truncate_all(database: Database) -> None:
    """Empty every table and restart the id sequences."""
    _guard(database.engine.url.render_as_string(hide_password=False))
    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with database.engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
