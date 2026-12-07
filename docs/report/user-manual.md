# SYNCHRO user manual

Commands are for Windows PowerShell, run from the repository root unless stated.

## 1. Prerequisites

| Needed for | Software |
|---|---|
| Docker route | Docker Desktop |
| Local (IDE) route | Docker Desktop (database), Python 3.12, Node 20 or newer, Eclipse SUMO **1.28** with `SUMO_HOME` set |

With the Docker route SUMO, Python and Node are inside the images; nothing else is installed.

## 2. Configuration (both routes)

```powershell
Copy-Item db.env.example db.env
Copy-Item backend\.env.example backend\.env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Paste the printed value as `JWT_SECRET` in `backend\.env`. The API refuses to start with `change-me` or with
fewer than 32 characters. Without Python, any random text of 32 or more characters will do.
Every setting is described in `backend\.env.example` and `db.env.example`. Neither `.env` file is committed.

## 3. Running with Docker

```powershell
docker compose up --build -d
docker compose ps          # db and api "healthy", web "Up"
```
Open **http://localhost:8080**. The database is migrated and seeded on every start (safe to repeat), including
the three demo scenarios. The first build downloads several hundred megabytes and takes some minutes.

```powershell
docker compose logs -f api # watch the server
docker compose down        # stop; data stays in Docker volumes
```
Another web port: `$env:WEB_PORT="8090"` before `docker compose up`.

## 4. Running locally (in the IDE)

Install once:
```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
cd ..\frontend
npm install
cd ..
```
In `backend\.env`, check `SUMO_HOME` (the default is `C:\Program Files (x86)\SUMO\`).

Start everything with one command:
```powershell
scripts\start-demo.cmd
```
It checks the installation and Docker, starts the database, applies migrations and demo data, opens the API and
the web app in their own windows and opens **http://localhost:5173**. Running it again reuses what is running.
Close the two windows to stop; `docker compose stop db` stops the database.

The same by hand: `docker compose up -d db`, then in `backend` (venv active) `alembic upgrade head`,
`python -m synchro.cli seed --demo`, `uvicorn synchro.api.main:app`; in `frontend` `npm run dev`.

## 5. Logins

| Role | Username | May |
|---|---|---|
| Admin | `admin` | everything |
| Analyst | `analyst` | create scenarios, start and stop runs, inject incidents |
| Viewer | `viewer` | watch and read |

The passwords are the `SEED_*_PASSWORD` values in your `backend\.env` (the example file has development values;
change them anywhere other people can reach). An existing account is never overwritten by seeding.

## 6. Using the application

1. **Start a run:** pick the network, a scenario (the "Demo" ones are ready-made), mode, speed.
2. **Watch:** 2D or 3D; Places jumps to junctions and features; Locate goes to an incident.
3. **Control:** pause, speed, stop, inject an incident.
4. **Results:** Run history, open a finished run.
5. **Compare:** pick two completed runs of one scenario (one adaptive, one fixed timer).

## 7. Running the tests

```powershell
docker compose up -d db
cd backend
.venv\Scripts\Activate.ps1
pytest                      # everything, with real SUMO (about 10 minutes)
pytest -m "not sumo"        # without SUMO (about 2 minutes)
cd ..\frontend
npm run lint; npm run typecheck; npm test; npm run build
```
The backend tests use their own database, `synchro_test`.

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Docker is not responding`, or `Docker Desktop is manually paused` | start Docker Desktop; unpause it from the whale icon |
| `SUMO_HOME does not exist` | set it in `backend\.env` to the folder that contains `bin\sumo.exe`. Spaces and a final backslash are fine; do not add quotes |
| `Set JWT_SECRET ...` or the api container restarts again and again | set `JWT_SECRET`; `docker compose logs api` shows the message |
| `port is already allocated` / address in use | another program has 8080, 5432, 8000 or 5173. Stop it, or set `WEB_PORT` / `DB_PORT` (Docker). `netstat -ano \| findstr :8000` shows the process id |
| Database password errors after editing `db.env` | the password is fixed when the volume is first created. Use the old one, or `docker compose down -v` (**deletes all data**) |
| Web page loads but sign-in says the server cannot be reached | the API is not running, or is on another port |
| "Too many runs at once" | four runs are active; stop one in Run history |
| 3D button shows a message and stays in 2D | the browser or computer cannot use WebGL |
