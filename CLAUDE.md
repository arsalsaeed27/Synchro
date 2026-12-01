# SYNCHRO — Smart Traffic Management and Optimization Simulator

Software Construction PBL, Phase 3 (implementation). Team: Arsal Saeed (M0–M3), Laiba Rehman (M4–M7).
SYNCHRO simulates signalised junctions in Rawalpindi/Islamabad with Eclipse SUMO and compares an
adaptive signal controller against today's fixed-timer signals, through a web app with a 3D live view.

## Read these before any work
- `docs/spec/ARCHITECTURE.md` — classes, entities, endpoints, status codes, exceptions (from the Phase 2 design)
- `docs/spec/SIMULATION.md` — networks, demand, controller algorithms, incidents, metrics
- `docs/spec/FRONTEND.md` — pages, design tokens, 3D Live Monitor, live-stream protocol
- `docs/spec/SC-CONCEPTS.md` — Software Construction concepts that MUST be visible in the code
- `docs/phase2/` — the approved design report and diagrams (PNG + PlantUML). This is the source of truth.

## Golden rules
1. **Phase 2 is the contract.** Class, method, entity, endpoint and enum names come from `docs/spec/ARCHITECTURE.md`
   and the diagrams. If you must deviate, do it, then add a row to `docs/design-changes.md` (what, why).
2. **One task at a time.** Each task arrives as a prompt with acceptance criteria. Finish them, then stop and
   summarise what you did, how to verify it, and anything that is not working. Do not start the next task.
3. **Nothing fake.** No hard-coded results, no mocked metrics outside tests, no placeholder endpoints that return
   canned data. If something can't work yet, say so in the summary.
4. **Quality gate before you say "done":** `ruff check`, `black --check`, `mypy --strict synchro`, `pytest` (backend);
   `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` (frontend). All green.
5. **Tests ship with the code** (see Testing below). A bug fixed = a regression test added.
6. **Log real bugs** you hit and fix in `docs/debugging-log.md` (symptom → how traced → root cause → fix → test).
   Never invent entries. These become the report's debugging case studies.
7. **Keep `docs/sc-concepts.md` current**: each concept → file and class/function where it is shown.
8. Small, reviewable commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`). One branch + PR per task (M0, M1 …).

## Environment (dev machines are Windows 11)
- Python 3.12 in `backend/.venv`; Node LTS; Docker Desktop; Eclipse SUMO 1.28 installed natively.
- `SUMO_HOME` (Arsal: `C:\Program Files (x86)\SUMO\`; may differ per laptop) has spaces and may end with a backslash: always use `pathlib`,
  never string-concatenate paths, never `shell=True`. Read SUMO_HOME via settings; tools live in `SUMO_HOME/tools`.
- Python packages `traci` and `sumolib` pinned to the installed SUMO version (1.28.x).
- `multiprocessing` uses **spawn** on Windows: worker entry points must be top-level functions, arguments
  picklable, and every script guarded by `if __name__ == "__main__":`.
- PostgreSQL 16 runs in Docker for development: `docker compose up -d db` (port 5432).
- **Pakistan drives on the left.** Every network is built with `netconvert --lefthand true`.

## Stack
Backend: FastAPI, Uvicorn, Pydantic v2 (+ pydantic-settings), SQLAlchemy 2.0 (sync, psycopg 3), Alembic, PyJWT,
pwdlib[bcrypt], traci, sumolib, NumPy, Pandas, ReportLab (PDF), pytest, pytest-cov, hypothesis, httpx, ruff, black, mypy.
Frontend: React 18, Vite, TypeScript (strict), Tailwind CSS, @react-three/fiber 8 + @react-three/drei 9 (Three.js),
Recharts, react-konva, TanStack Query, Axios, React Router, Zustand (live-run state), Vitest + React Testing Library.

## Repository layout
```
backend/
  pyproject.toml            # deps + ruff/black/mypy/pytest config
  alembic/                  # migrations
  synchro/
    config.py               # Settings (pydantic-settings): DB URL, SUMO_HOME, JWT secret, limits
    errors.py               # exception hierarchy (ARCHITECTURE.md)
    ids.py                  # NewType ids
    domain/                 # enums.py, entities.py (SQLAlchemy), value_objects.py (frozen dataclasses)
    sim/                    # traffic_simulator.py (Protocol), sumo_traci_adapter.py, demand_generator.py, geometry.py
    control/                # signal_controller.py (ABC), adaptive_controller.py, fixed_timer_controller.py,
                            # controller_factory.py, safety_guard.py, coordination_module.py, incident_manager.py,
                            # network_graph.py (recursive + iterative traversal)
    runtime/                # simulation_runner.py, simulation_manager.py, events.py (RunEventListener),
                            # metrics_collector.py, live_stream_broadcaster.py
    repositories/  services/  security/
    api/                    # main.py, deps.py, error_handlers.py, routers/
    cli.py                  # python -m synchro.cli run|compare|build-networks|seed
  tests/                    # unit/, property/, integration/, conftest.py, fakes/fake_simulator.py
sumo/
  build/                    # Python scripts that generate every network from source (reproducible)
  networks/<name>/          # .net.xml, detectors .add.xml, polygons .poly.xml, vtypes.add.xml, geometry.json
frontend/                   # Vite app (src/pages, src/components, src/three, src/api, src/state)
docs/                       # specs, process templates, logs, screenshots, results
docker-compose.yml          # db (M0); web + api + db (M6)
.github/workflows/ci.yml
```

## Testing (minimum)
- Unit tests for every controller rule, SafetyGuard (boundary values 9/10/11 s and 59/60/61 s), incident effects,
  metrics maths, repositories, services. Use `tests/fakes/fake_simulator.py` (satisfies the TrafficSimulator Protocol).
- Hypothesis property tests: SafetyGuard never produces green < 10 s or > 60 s (except emergency pre-emption rules),
  every SWITCH is padded with yellow 3 s + all-red 2 s; recursive and iterative graph traversal return equal sets.
- Integration tests (httpx + test DB) for every endpoint and every status code in ARCHITECTURE.md.
- One SUMO smoke test (marked `sumo`) that runs a real network for 120 steps through TraCI.
- Coverage target ≥ 80 % on `synchro/control` and `synchro/runtime`.

## Coding standards
- Full type hints; `mypy --strict` clean. Value objects are frozen dataclasses. No `print` — use `logging`
  with the run id in every log line. Docstrings on public classes and methods (what + why, not how).
- Constants live in one place (`TimingLimits`, `Settings`); no magic numbers in logic.
- Errors: raise the specific `SynchroError` subclass; chain with `raise ... from e`; never `except Exception: pass`.
- Comments where a Software Construction concept is demonstrated start with `# SC:` and name it
  (e.g. `# SC: narrowing conversion — float seconds to int, explicit round + clamp`). Keep them short.

## Run it (fill in as tasks land)
- Backend: `cd backend && .venv\Scripts\activate && uvicorn synchro.api.main:app --reload`
- DB: `docker compose up -d db` then `alembic upgrade head` then `python -m synchro.cli seed`
- Frontend: `cd frontend && npm run dev`
- CLI comparison: `python -m synchro.cli compare --network synchro_town --scenario rush_hour --seed 2026`
