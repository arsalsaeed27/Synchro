"""Property: whatever the ambulances do, every green is cleared before another green.

Random demand, random ambulance appearances (arm, time, duration, flickering) and random
pedestrians drive the real runner; the recorded signal states are checked.
"""

from __future__ import annotations

from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from synchro.control.controller_factory import ControllerFactory
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import EmergencyVehicle
from synchro.domain.value_objects import ScenarioSpec, ScoreWeights, SignalAhead, TimingLimits
from synchro.ids import EdgeId, IncidentId, RunId, TlsId, VehicleId
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from tests.fakes.fake_simulator import FakeSimulator, make_junction, make_network
from tests.fakes.signal_trace import assert_always_cleared

C = TlsId("C")
DURATION = 300
JUNCTION = make_junction(
    "C", (("E–W", ("E", "W"), 40), ("N–S", ("N", "S"), 40), ("WALK", ("P",), 15))
)
# arms in link order (sorted): E, N, P, S, W
VEHICLE_LINKS = [0, 1, 3, 4]

window = st.tuples(
    st.sampled_from(VEHICLE_LINKS),
    st.integers(min_value=1, max_value=DURATION - 1),
    st.integers(min_value=1, max_value=120),
)
rate = st.floats(min_value=0.0, max_value=0.4)


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    windows=st.lists(window, max_size=6),
    ns=rate,
    ew=rate,
    peds=st.lists(st.integers(min_value=1, max_value=DURATION - 1), max_size=15),
)
def test_preemption_never_skips_clearance(
    windows: list[tuple[int, int, int]], ns: float, ew: float, peds: list[int]
) -> None:
    def script(vid: VehicleId, t: float) -> SignalAhead | None:
        for link, start, length in windows:
            if start <= t < start + length:
                return SignalAhead(C, link, 80.0)
        return None

    sim = FakeSimulator(
        rates={C: {"N": ns, "S": ns, "E": ew, "W": ew}},
        ped_arrivals={C: [float(p) for p in peds]},
        signal_script=script,
    )
    incident = EmergencyVehicle(
        incident_id=IncidentId(1), target_edge_id=EdgeId("w_in"), duration_sec=DURATION
    )
    limits = TimingLimits()
    SimulationRunner(
        RunRequest(
            RunId(1),
            ScenarioSpec("p", "fake", DemandType.ROUTINE, DURATION, 1),
            ControlMode.ADAPTIVE,
            incidents=(incident,),
        ),
        make_network(JUNCTION),
        [Path("x.rou.xml")],
        sim,
        ControllerFactory(limits, ScoreWeights()),
        limits,
    ).execute()
    assert_always_cleared(sim, JUNCTION, limits.yellow, limits.all_red)
