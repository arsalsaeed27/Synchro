"""Application settings, read from environment variables and ``backend/.env``.

All tunable constants live here (or in ``TimingLimits``) so that no logic contains magic numbers.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from synchro.domain.value_objects import ScoreWeights, TimingLimits
from synchro.errors import SumoStartError

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
ENV_FILE = BACKEND_DIR / ".env"
NETWORK_BUILD_SCRIPT = REPO_ROOT / "sumo" / "build" / "build_networks.py"


class Settings(BaseSettings):
    """Typed configuration. Environment variables override ``backend/.env``.

    Nested timing limits can be overridden with e.g. ``TIMING__MIN_GREEN=12``.
    """

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",  # backend/.env also holds POSTGRES_* for docker compose
    )

    database_url: str = "postgresql+psycopg://synchro:synchro@localhost:5432/synchro"
    # Accounts created by `python -m synchro.cli seed`. No defaults here on purpose: they come from
    # the environment (see .env.example for the development values).
    seed_admin_username: str | None = None
    seed_admin_password: SecretStr | None = None
    seed_analyst_username: str | None = None
    seed_analyst_password: SecretStr | None = None
    seed_viewer_username: str | None = None
    seed_viewer_password: SecretStr | None = None
    # API
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    login_max_failures: int = Field(default=5, gt=0)  # per client and username ...
    login_window_sec: int = Field(default=60, gt=0)  # ... within this many seconds
    bcrypt_rounds: int = Field(default=12, ge=4, le=16)  # tests lower it to stay fast
    max_upload_mb: int = Field(default=20, gt=0)  # network import
    imports_dir: Path = REPO_ROOT / "sumo" / "imported"  # uploaded networks (git-ignored)
    stream_queue_size: int = Field(default=100, ge=10)  # messages buffered per live viewer
    sumo_home: Path | None = None
    jwt_secret: SecretStr = SecretStr("change-me")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, gt=0)
    max_concurrent_runs: int = Field(default=4, gt=0)
    traci_base_port: int = Field(default=8813, gt=1024, lt=65536)
    # automatic incidents per simulated hour (incident_scheduler.DEFAULT_PER_HOUR)
    incidents_per_hour: int = Field(default=55, ge=1, le=120)
    preempt_distance_m: float = Field(default=150.0, gt=0)  # emergency detection range
    timing: TimingLimits = Field(default_factory=TimingLimits)
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    networks_dir: Path = REPO_ROOT / "sumo" / "networks"
    runs_dir: Path = REPO_ROOT / "sumo" / "runs"  # generated routes and SUMO logs (git-ignored)

    def require_sumo_home(self) -> Path:
        """Return SUMO_HOME as a Path, or raise if it is not configured or does not exist."""
        if self.sumo_home is None:
            raise SumoStartError("SUMO_HOME is not set (environment or backend/.env)")
        # pathlib copes with spaces and a trailing backslash in "C:\Program Files (x86)\SUMO\".
        home = self.sumo_home.expanduser().resolve()
        if not home.is_dir():
            raise SumoStartError(f"SUMO_HOME does not exist: {home}")
        return home

    @property
    def sumo_tools_dir(self) -> Path:
        """``SUMO_HOME/tools`` (randomTrips.py, osmGet.py, …)."""
        return self.require_sumo_home() / "tools"

    def sumo_binary(self, name: str) -> Path:
        """Path to a SUMO executable such as ``sumo``, ``sumo-gui`` or ``netconvert``."""
        exe = f"{name}.exe" if os.name == "nt" else name
        path = self.require_sumo_home() / "bin" / exe
        if not path.is_file():
            raise SumoStartError(f"SUMO binary not found: {path}")
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached; call ``get_settings.cache_clear()`` in tests)."""
    return Settings()
