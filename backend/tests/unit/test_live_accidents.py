"""Where and how often live accidents happen."""

from __future__ import annotations

from synchro.control.live_accidents import (
    CHECK_SEC,
    MAX_ACTIVE,
    MIN_GAP_SEC,
    AccidentGenerator,
    CrashCandidate,
    View,
)
from synchro.domain.incidents import Breakdown
from synchro.ids import EdgeId, IncidentId, VehicleId


def pair(name: str, x: float) -> CrashCandidate:
    return CrashCandidate(VehicleId(f"{name}a"), VehicleId(f"{name}b"), EdgeId(name), 0, x, 0.0)


PAIRS = [pair("near", 0.0), pair("far", 500.0)]


def test_accidents_are_likelier_in_view_and_spaced_out() -> None:
    seen = unseen = 0
    for seed in range(40):
        generator = AccidentGenerator(seed)
        generator.view = View(0, 0, 60)
        times = []
        for t in range(0, 3600, CHECK_SEC):
            crash = generator.decide(t, PAIRS, ())
            if crash:
                times.append(t)
                assert crash.in_view == (crash.target_edge_id == "near")
                seen += crash.in_view
                unseen += not crash.in_view
        assert all(b - a >= MIN_GAP_SEC for a, b in zip(times, times[1:], strict=False))
        assert len(times) <= 3600 // MIN_GAP_SEC
    assert seen > 2 * unseen > 0


def test_never_beyond_the_cap() -> None:
    running = [
        Breakdown(incident_id=IncidentId(i), target_edge_id=EdgeId(f"x{i}"))
        for i in range(MAX_ACTIVE)
    ]
    generator = AccidentGenerator(1)
    generator.view = View(0, 0, 60)
    assert all(generator.decide(t, PAIRS, running) is None for t in range(0, 36000, CHECK_SEC))
