"""SumoSession: whatever happens, the simulator is closed. (No traci import here, so the runner and
anything that imports it stay free of it.)"""

from __future__ import annotations

from types import TracebackType

from synchro.sim.traffic_simulator import SimulationConfig, TrafficSimulator


class SumoSession:
    """Context manager that ALWAYS closes the simulator, whatever happens inside the block.

    ``with SumoSession(sim, cfg) as s: ...`` — Java equivalent: try-with-resources on an
    AutoCloseable.
    """

    def __init__(self, simulator: TrafficSimulator, cfg: SimulationConfig) -> None:
        self._simulator = simulator
        self._cfg = cfg

    def __enter__(self) -> TrafficSimulator:
        try:
            self._simulator.start(self._cfg)
        except BaseException:
            self._simulator.close()  # a half-started SUMO must not be left running
            raise
        return self._simulator

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # SC: exception handling — cleanup runs on success AND on any error; returning None
        # means the original exception (if any) keeps propagating.
        self._simulator.close()
