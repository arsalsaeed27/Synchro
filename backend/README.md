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
docker compose up -d db
docker compose ps                    # STATUS should show "(healthy)"
```

## 4. Quality gate (run inside backend\ with the venv active)
```powershell
ruff check .
black --check .
mypy --strict synchro
pytest                               # everything, including the SUMO tests
pytest -m "not sumo"                 # what CI runs (no SUMO on CI)
pytest -m sumo -v                    # only the tests that start a real SUMO
pytest --cov=synchro --cov-report=term-missing
# network builders (outside the package):
ruff check --config pyproject.toml ..\sumo\build
black --config pyproject.toml --check ..\sumo\build\build_networks.py ..\sumo\build\netbuild.py ..\sumo\build\demo_junction.py ..\sumo\build\synchro_town.py
```

## 5. Simulation CLI (inside backend\ with the venv active)
```powershell
python -m synchro.cli build-networks                 # rebuild sumo\networks\* from sumo\build\
python -m synchro.cli build-networks --only demo_junction
python -m synchro.cli compare --network demo_junction --scenario rush_hour --seed 2026
python -m synchro.cli run --network synchro_town --scenario school_dismissal --mode adaptive --seed 1 --duration 900
python -m synchro.cli run --network demo_junction --scenario routine --mode fixed --seed 1 --gui --speed 3x
python -m synchro.cli -v run ...                     # debug log: every controller decision + reason
```
Scenarios: `routine`, `rush_hour`, `school_dismissal`, `uneven`. Default duration 3600 s. Route files and SUMO
logs go to `sumo\runs\` (git-ignored).

View a network without traffic: `sumo-gui -c ..\sumo\networks\synchro_town\synchro_town.sumocfg`.
