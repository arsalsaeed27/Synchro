"""Checks on the sequence of signal states a runner produced (shared by pre-emption tests)."""

from __future__ import annotations

from synchro.domain.network_spec import JunctionSpec
from synchro.ids import TlsId
from tests.fakes.fake_simulator import FakeSimulator


def stages(sim: FakeSimulator, junction: JunctionSpec) -> list[tuple[float, int, str]]:
    """(time, logical phase, "G"|"Y"|"R") for every state change of one junction."""
    out = []
    for t, tls, index in sim.set_phase_calls:
        if tls != TlsId(junction.tls_id):
            continue
        p = junction.phase_of_sumo_index(index)
        phase = junction.phases[p]
        kind = {phase.green_index: "G", phase.yellow_index: "Y", phase.all_red_index: "R"}[index]
        out.append((t, p, kind))
    return out


def assert_always_cleared(
    sim: FakeSimulator, junction: JunctionSpec, yellow: int = 3, all_red: int = 2
) -> int:
    """Every green ends with its own yellow (>= 3 s) and all-red (>= 2 s) before any other green.

    Only one phase's program state is ever shown, so with this two conflicting greens can never be
    displayed at the same time nor follow each other without clearance. Returns the number of
    transitions checked.
    """
    seq = stages(sim, junction)
    checked = 0
    for i, (_, phase, kind) in enumerate(seq[:-1]):
        t_next, next_phase, next_kind = seq[i + 1]
        t = seq[i][0]
        if kind == "G":
            assert (next_kind, next_phase) == (
                "Y",
                phase,
            ), f"green not followed by yellow: {seq[i:i+2]}"
        elif kind == "Y":
            assert (next_kind, next_phase) == (
                "R",
                phase,
            ), f"yellow not followed by red: {seq[i:i+2]}"
            assert t_next - t >= yellow, f"yellow too short: {seq[i:i+2]}"
        else:
            assert next_kind == "G", f"all-red not followed by green: {seq[i:i+2]}"
            assert t_next - t >= all_red, f"all-red too short: {seq[i:i+2]}"
            checked += 1
    return checked
