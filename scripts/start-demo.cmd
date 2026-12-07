@echo off
rem SYNCHRO demo: database, migrations, demo data, API and web app, then the browser.
rem Safe to run again: whatever is already running is reused.
rem Usage: scripts\start-demo.cmd [--no-browser]
setlocal
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "PY=%ROOT%\backend\.venv\Scripts\python.exe"

echo [1/6] Checking the installation...
if not exist "%PY%" goto no_venv
if not exist "%ROOT%\backend\.env" goto no_env
if not exist "%ROOT%\db.env" goto no_dbenv
if not exist "%ROOT%\frontend\node_modules" goto no_modules
findstr /b /c:"JWT_SECRET=change-me" "%ROOT%\backend\.env" >nul && goto no_secret

echo [2/6] Checking Docker...
docker info >nul 2>&1
if errorlevel 1 goto no_docker

echo [3/6] Starting the database...
pushd "%ROOT%"
docker compose up -d --wait db
if errorlevel 1 (popd & goto no_db)
popd

echo [4/6] Applying migrations and demo data...
pushd "%ROOT%\backend"
"%PY%" -m alembic upgrade head
if errorlevel 1 (popd & goto no_migrate)
"%PY%" -m synchro.cli seed --demo
if errorlevel 1 (popd & goto no_seed)
popd

echo [5/6] Starting the API and the web app...
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  start "SYNCHRO API" /d "%ROOT%\backend" cmd /k ""%PY%" -m uvicorn synchro.api.main:app --port 8000"
) else (
  curl -s http://127.0.0.1:8000/openapi.json | findstr /c:"SYNCHRO API" >nul || goto port_8000
  echo       The API is already running on port 8000: reusing it.
)
netstat -ano | findstr /r /c:":5173 .*LISTENING" >nul
if errorlevel 1 (
  start "SYNCHRO web" /d "%ROOT%\frontend" cmd /k "npm run dev -- --port 5173 --strictPort"
) else (
  curl -s http://localhost:5173/ | findstr /c:"<title>SYNCHRO</title>" >nul || goto port_5173
  echo       The web app is already running on port 5173: reusing it.
)

echo [6/6] Waiting for both to answer...
set /a TRIES=0
:wait
curl -s -f http://127.0.0.1:8000/openapi.json >nul 2>&1 && curl -s -f http://localhost:5173/ >nul 2>&1 && goto ready
set /a TRIES+=1
if %TRIES% geq 180 goto not_ready
ping -n 2 127.0.0.1 >nul
goto wait

:ready
echo.
echo SYNCHRO is ready: http://localhost:5173
echo Sign in as analyst (password: SEED_ANALYST_PASSWORD in backend\.env).
if /i not "%~1"=="--no-browser" start "" http://localhost:5173
exit /b 0

:no_venv
echo ERROR: backend\.venv is missing. See docs\report\user-manual.md, "Install".
exit /b 1
:no_env
echo ERROR: backend\.env is missing. Copy backend\.env.example to backend\.env and edit it.
exit /b 1
:no_dbenv
echo ERROR: db.env is missing. Copy db.env.example to db.env.
exit /b 1
:no_modules
echo ERROR: frontend\node_modules is missing. Run "npm install" in the frontend folder.
exit /b 1
:no_secret
echo ERROR: JWT_SECRET in backend\.env is still "change-me". Set a random value of 32+ characters.
exit /b 1
:no_docker
echo ERROR: Docker is not responding. Start Docker Desktop ^(and unpause it^), then run this again.
exit /b 1
:no_db
echo ERROR: the database did not become healthy. Is port 5432 used by another PostgreSQL?
exit /b 1
:no_migrate
echo ERROR: migrations failed. Check that DATABASE_URL in backend\.env matches db.env.
exit /b 1
:no_seed
echo ERROR: seeding failed. Check the SEED_* values in backend\.env.
exit /b 1
:port_8000
echo ERROR: port 8000 is used by another program. Close it and run this again.
exit /b 1
:port_5173
echo ERROR: port 5173 is used by another program. Close it and run this again.
exit /b 1
:not_ready
echo ERROR: the servers did not answer within three minutes. Read the "SYNCHRO API" and "SYNCHRO web" windows.
exit /b 1
