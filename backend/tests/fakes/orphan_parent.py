"""A stand-in API process: starts one real run, prints the worker pid and waits to be killed."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from synchro.ids import RunId
from synchro.runtime.simulation_manager import SimulationManager
from tests.real_runs import FrameCounter, real_job


def main() -> None:
    manager = SimulationManager(1)
    counter = FrameCounter()
    manager.configure(1, lambda _job: [counter])
    manager.launch(real_job(Path(sys.argv[1]), run_id=77, port=int(sys.argv[2])), manager.reserve())
    while not counter.frames:
        time.sleep(0.1)
    print(manager.process_id(RunId(77)), flush=True)
    time.sleep(120)


if __name__ == "__main__":
    main()
