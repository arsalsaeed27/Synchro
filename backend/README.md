# SYNCHRO backend

Python 3.12 · FastAPI · SQLAlchemy 2 · TraCI (SUMO 1.28). Commands below are for **Windows 11, PowerShell**,
run from the repository root unless stated.

## Prerequisites
- Python 3.12 (`py -3.12 --version`)
- Eclipse SUMO **1.28** installed natively, with `SUMO_HOME` set (e.g. `C:\Program Files (x86)\SUMO\`)
- Docker Desktop (for PostgreSQL)

## 1. Create the virtual environment and install everything
```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1          # cmd.exe: .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```
If PowerShell refuses to run `Activate.ps1`, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

`traci` and `sumolib` are pinned to `1.28.*` to match the installed SUMO. If your SUMO version differs, change
both pins in `pyproject.toml` to your version.

## 2. Configure
```powershell
Copy-Item .env.example .env          # still inside backend\
```
Edit `backend\.env`: set `SUMO_HOME` to your SUMO folder and a real `JWT_SECRET`
(`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Never commit `.env`.

## 3. Database
```powershell
cd ..                                # repository root
Copy-Item db.env.example db.env      # database credentials (once)
docker compose up -d db
docker compose ps                    # STATUS should show "(healthy)"
```

Then create the tables and the demo data, and start the API (inside backend/, venv active):
```powershell
alembic upgrade head
python -m synchro.cli seed          # users from SEED_* in .env, 3 networks, 12 scenarios
uvicorn synchro.api.main:app        # http://localhost:8000/docs
```
Run ONE uvicorn worker: the simulation manager lives in that process. Endpoints, the live stream and
the end-to-end check (`scripts/demo_flow.py`) are described in [HANDOFF.md](../HANDOFF.md).

## 4. Quality gate (run inside backend\ with the venv active)
```powershell
ruff check .
black --check .
mypy --strict synchro tests
pytest                               # everything; needs the database and SUMO
pytest -m "not sumo"                 # CI job "backend"; CI job "sumo" runs the rest (SUMO from pip)
pytest -m sumo -v                    # only the tests that start a real SUMO
pytest --cov=synchro --cov-report=term-missing
# tests use their own database, synchro_test, on the same server (created automatically)
# network builders and scripts (outside the package):
ruff check --config pyproject.toml ..\sumo\build ..\scripts
black --config pyproject.toml --check ..\sumo\build\build_networks.py ..\sumo\build\netbuild.py ..\sumo\build\demo_junction.py ..\sumo\build\synchro_town.py
```

## 5. Simulation CLI (inside backend\ with the venv active)
```powershell
python -m synchro.cli build-networks                 # rebuild sumo\networks\* from sumo\build\
python -m synchro.cli build-networks --only murree_road
python -m synchro.cli compare --network synchro_town --scenario rush_hour --seed 2026
python -m synchro.cli compare --all --json ..\docs\results\comparison-seed2026.json
python -m synchro.cli run --network synchro_town --scenario school_dismissal --mode adaptive --seed 1 --duration 900
python -m synchro.cli -v run ...                     # debug log: every controller decision + reason
```
Networks: `demo_junction`, `synchro_town`, `murree_road`. Scenarios: `routine`, `rush_hour`,
`school_dismissal`, `uneven` (murree_road has no school zone, so there `school_dismissal` equals
`routine`). Default duration 3600 s. `--no-coordination` switches off the spillback guard and green
wave. Route files and SUMO logs go to `sumo\runs\` (git-ignored).

### Incidents
`--incident TYPE:EDGE[:START[:DURATION[:VALUE]]]`, repeatable, in `run` and in a single `compare`.

| TYPE | VALUE |
|---|---|
| `lane_closure` | lane index (0 = kerb lane) |
| `road_blockage` | none |
| `speed_restriction` | km/h |
| `demand_surge` | multiplier (default 2.5) |
| `ambulance` | none |

### Watch it in sumo-gui
`--gui` opens sumo-gui and starts at once; `--speed 3x` paces it to three times real time (without it
the window runs at the GUI's own delay). Decision reasons appear in the terminal with `-v`.
```powershell
# networks alone (fixed 90 s plan, no traffic)
& "$env:SUMO_HOME\bin\sumo-gui.exe" -c ..\sumo\networks\synchro_town\synchro_town.sumocfg
& "$env:SUMO_HOME\bin\sumo-gui.exe" -c ..\sumo\networks\murree_road\murree_road.sumocfg

# coordinated adaptive control
python -m synchro.cli run --network synchro_town --scenario uneven --mode adaptive --seed 2026 --duration 900 --gui --speed 3x
python -m synchro.cli run --network murree_road --scenario rush_hour --mode adaptive --seed 2026 --duration 900 --gui --speed 6x

# ambulance pre-emption: watch J1 -> J2 -> J3 turn green ahead of the white-and-red vehicle (from t = 120 s)
python -m synchro.cli -v run --network synchro_town --scenario rush_hour --mode adaptive --seed 2026 --duration 420 --incident ambulance:eb_p3_j3:120:300 --gui --speed 3x

# incidents: lane closure between J2 and J3, then a blocked road (spillback back to J2)
python -m synchro.cli -v run --network synchro_town --scenario rush_hour --mode adaptive --seed 2026 --duration 900 --incident lane_closure:eb_p3_j3:120:300:1 --incident road_blockage:eb_u_p3:500:240 --gui --speed 6x
```
In sumo-gui use *Locate → Vehicle* and pick `emergency_1.added.0` to follow the ambulance.
