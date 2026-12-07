"""Container start: migrate, seed (idempotent), then serve. Python, so line endings cannot break."""

from __future__ import annotations

import os
import subprocess
import sys
from urllib.parse import quote


def database_url() -> str:
    """The connection string for the ``db`` service, from the values in db.env."""
    env = os.environ
    user = quote(env["POSTGRES_USER"], safe="")
    password = quote(env["POSTGRES_PASSWORD"], safe="")
    host = env.get("POSTGRES_HOST", "db")
    return f"postgresql+psycopg://{user}:{password}@{host}:5432/{env['POSTGRES_DB']}"


def main() -> None:
    os.environ["DATABASE_URL"] = database_url()
    for command in (["alembic", "upgrade", "head"], ["synchro.cli", "seed", "--demo"]):
        subprocess.run([sys.executable, "-m", *command], check=True)
    # One process: the simulation manager lives in it. Only Nginx can reach this port, so its
    # X-Forwarded-For header is trusted (the login throttle needs the real client address).
    os.execv(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "synchro.api.main:app", "--host", "0.0.0.0",
         "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"],
    )  # fmt: skip


if __name__ == "__main__":
    main()
