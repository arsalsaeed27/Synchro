"""Settings: env overrides, nested timing limits and SUMO path handling."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.domain.value_objects import TimingLimits
from synchro.errors import DomainValidationError, SumoStartError


def _settings(sumo_home: Path | None = None) -> Settings:
    # _env_file=None: ignore the developer's backend/.env so tests are deterministic.
    return Settings(_env_file=None, sumo_home=sumo_home)


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    monkeypatch.setenv("TIMING__MIN_GREEN", "12")
    s = _settings()
    assert s.database_url == "postgresql+psycopg://u:p@db:5432/x"
    assert s.timing == TimingLimits(min_green=12)


def test_invalid_timing_from_env_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIMING__MIN_GREEN", "90")
    with pytest.raises(DomainValidationError, match="min_green"):
        _settings()


def test_missing_sumo_home_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUMO_HOME", raising=False)
    with pytest.raises(SumoStartError, match="not set"):
        _settings().require_sumo_home()


def test_sumo_home_with_spaces_and_trailing_separator(tmp_path: Path) -> None:
    home = tmp_path / "Program Files (x86)" / "SUMO"
    (home / "bin").mkdir(parents=True)
    (home / "tools").mkdir()
    exe = "sumo.exe" if os.name == "nt" else "sumo"
    (home / "bin" / exe).write_bytes(b"")

    # Like the real SUMO_HOME on Windows: spaces in the path and a trailing separator.
    s = _settings(sumo_home=Path(str(home) + os.sep))
    assert s.require_sumo_home() == home.resolve()
    assert s.sumo_tools_dir == home.resolve() / "tools"
    assert s.sumo_binary("sumo") == home.resolve() / "bin" / exe
    with pytest.raises(SumoStartError, match="netconvert"):
        s.sumo_binary("netconvert")
