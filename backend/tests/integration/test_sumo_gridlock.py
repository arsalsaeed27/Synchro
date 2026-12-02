"""synchro_town must not grid-lock: no teleports under adaptive control (M2 tuning)."""

from __future__ import annotations

from pathlib import Path

import pytest

from synchro.config import Settings
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import RunId
from synchro.runtime.comparison import run_once
from synchro.sim.demand_generator import DemandGenerator

pytestmark = [pytest.mark.sumo, pytest.mark.integration]


@pytest.mark.parametrize(
    "demand", [DemandType.RUSH_HOUR, DemandType.UNEVEN, DemandType.SCHOOL_DISMISSAL]
)
def test_no_teleports_under_adaptive(
    settings: Settings, tmp_path: Path, demand: DemandType
) -> None:
    isolated = settings.model_copy(update={"runs_dir": tmp_path})
    scenario = ScenarioSpec(
        "gridlock", "synchro_town", demand, 3600, 2026, coordination_enabled=True
    )
    routes = DemandGenerator(isolated).generate_routes(scenario)
    run_once(isolated, scenario, ControlMode.ADAPTIVE, RunId(1), routes)
    log = tmp_path / "synchro_town" / "logs" / "run1-adaptive" / "sumo.log"
    assert "Teleporting" not in log.read_text(encoding="utf-8", errors="replace")
