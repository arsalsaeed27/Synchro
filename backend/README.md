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
pytest                               # everything, including the SUMO smoke test
pytest -m "not sumo"                 # what CI runs (no SUMO on CI)
pytest -m sumo -v                    # only the SUMO smoke test
pytest --cov=synchro --cov-report=term-missing
```
