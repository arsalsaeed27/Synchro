# HANDOFF: backend complete (M0–M3) → frontend (M4–M7)

For Laiba. Commands are Windows 11 PowerShell. The interactive API reference is
`http://localhost:8000/docs` once the server runs.

## 1. Run it on a fresh laptop

Prerequisites: Git, Python 3.12, Node LTS, Docker Desktop (running), Eclipse SUMO **1.28** with `SUMO_HOME` set.
Clone the repository, then start at its root.

```powershell
# backend environment
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"

# configuration
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as JWT_SECRET in .env
```
In `backend\.env` set `JWT_SECRET` (the API refuses to start with the placeholder or fewer than 32 characters)
and check `SUMO_HOME`.

```powershell
# database (from the repository root; compose reads db.env)
cd ..
Copy-Item db.env.example db.env
docker compose up -d db
docker compose ps                    # wait for "(healthy)"

# tables, demo data, server
cd backend
alembic upgrade head
python -m synchro.cli seed           # 3 users, 3 networks, 12 scenarios; safe to repeat
uvicorn synchro.api.main:app         # http://localhost:8000/docs
```
The networks and their `geometry.json` are committed, so nothing needs building.
Run **one** uvicorn process (no `--workers`).

### Quick check that a run streams
In a second PowerShell window:
```powershell
cd backend
.venv\Scripts\Activate.ps1
python ..\scripts\demo_flow.py
```
It signs in as the analyst, creates a scenario, runs adaptive and fixed-timer, watches both over the
WebSocket, prints the results and the comparison, and ends with `OK: every step succeeded` (exit status 1
otherwise). Options: `--base-url`, `--network`, `--duration` (default 300 s), `--seed`. It reads the
credentials from `SYNCHRO_USERNAME` / `SYNCHRO_PASSWORD`, else `SEED_ANALYST_*` in `backend\.env`.
Keep `--duration` at 600 or more if you want numbers worth showing; very short runs are dominated by warm-up.

## 2. Demo accounts and roles

| Role | Username | May do |
|---|---|---|
| ADMIN | `admin` | everything, plus users and network import |
| ANALYST | `analyst` | scenarios, runs, incidents, results |
| VIEWER | `viewer` | read and watch only |

Passwords are the `SEED_*_PASSWORD` development values in `backend\.env.example`. Seeding never overwrites an
existing account.

## 3. Conventions

- Base path `/api`. Send `Authorization: Bearer <token>` on everything except login. Tokens last 60 minutes;
  there is no refresh, so on any 401 go to `/login`.
- Paged lists (`users`, `networks`, `scenarios`, `runs`, `decisions`, `metrics`) take `limit` and `offset` and
  return `{"items": [...], "total": n, "limit": n, "offset": n}`. `GET /runs/{id}/incidents` is a plain array.
- Request bodies are strict: `"900"` or `true` where a number belongs is a 422.
- Timestamps are ISO 8601 UTC. `t`, `sim_time_sec`, `start_at_sec` are simulation seconds.
- CORS origins come from `CORS_ORIGINS`. The Vite proxy for `/api` and `/ws` also works.

### Errors
Every error has one shape (`run_id` only when it concerns a run):
```json
{"error":"DomainValidationError","message":"duration_sec must be 60 to 7200"}
{"error":"AuthError","message":"Sign in first: no access token was sent"}
```
| Status | Meaning |
|---|---|
| 401 | no, bad or expired token; wrong login (same message for unknown user and wrong password) |
| 403 | signed in, but the role may not do this |
| 404 | unknown id |
| 409 | state conflict: run not active, username taken, scenario has runs, last admin, overlapping incidents, comparing an unfinished run |
| 422 | invalid input |
| 429 | 4 runs already active, or 5 failed logins within 60 s |
| 500 | server fault, generic message; details are in the server log |

## 4. Endpoints (27)

| Method and path | Roles | Success |
|---|---|---|
| POST `/auth/login` | public | 200 `{access_token, token_type, expires_in, user}` |
| GET `/auth/me` | all | 200 user |
| GET, POST `/users` | ADMIN | 200 page, 201 user |
| PATCH `/users/{id}/role` | ADMIN | 200 |
| DELETE `/users/{id}` | ADMIN | 204 |
| GET `/networks`, `/networks/{id}` | all | 200 |
| POST `/networks` (multipart) | ADMIN | 201 |
| GET `/networks/{id}/geometry` | all | 200 |
| GET `/scenarios`, `/scenarios/{id}` | all | 200 |
| POST `/scenarios` | ADMIN, ANALYST | 201 |
| PATCH `/scenarios/{id}` | ADMIN, ANALYST | 200 (409 once it has runs) |
| DELETE `/scenarios/{id}` | ADMIN, ANALYST | 204 (409 once it has runs) |
| POST `/runs` | ADMIN, ANALYST | 202 `{run_id, status}` |
| GET `/runs`, `/runs/{id}` | all | 200; filters `scenario_id`, `run_status` |
| PATCH `/runs/{id}` | ADMIN, ANALYST | 200 (pause, resume, speed) |
| DELETE `/runs/{id}` | ADMIN, ANALYST | 202 (stop) |
| GET `/runs/{id}/decisions`, `/metrics`, `/incidents` | all | 200 |
| POST `/runs/{id}/incidents` | ADMIN, ANALYST | 201 |
| DELETE `/incidents/{id}` | ADMIN, ANALYST | 202 |
| GET `/results/{run_id}/compare` | all | 200, or 202 while the other run is not finished |
| GET `/results/{comparison_id}/export?format=csv\|pdf` | all | 200 file |

Seeded ids on a fresh database: networks 1 `demo_junction`, 2 `synchro_town`, 3 `murree_road`. Do not hard-code
them in the frontend; list them.

### Example requests
```text
POST /api/auth/login        {"username":"analyst","password":"<from .env.example>"}
POST /api/users             {"username":"sana","password":"<8+ characters>","role":"ANALYST"}
PATCH /api/users/4/role     {"role":"VIEWER"}
POST /api/networks          form fields: name, net_file (.net.xml), poly_file (optional); max 20 MB
POST /api/scenarios         {"name":"Evening peak","network_id":2,"demand_type":"RUSH_HOUR",
                             "duration_sec":900,"random_seed":2026,"coordination_enabled":true,
                             "vehicle_mix":{"car":0.55,"motorcycle":0.30,"rickshaw":0.06,"wagon":0.04,"bus":0.03,"truck":0.02},
                             "incidents":[{"type":"LANE_CLOSURE","target_edge_id":"eb_j2_u",
                                           "start_at_sec":300,"duration_sec":240,"lane_index":0}]}
PATCH /api/scenarios/13     {"duration_sec":1200}
POST /api/runs              {"scenario_id":13,"mode":"ADAPTIVE","speed":"3x"}
PATCH /api/runs/3           {"paused":true}          or {"speed":"max"}
POST /api/runs/3/incidents  {"type":"ROAD_BLOCKAGE","target_edge_id":"eb_j2_u","duration_sec":120}
GET  /api/results/3/compare
GET  /api/results/2/export?format=pdf
```
- Enums: `demand_type` ROUTINE, RUSH_HOUR, SCHOOL_DISMISSAL, UNEVEN · `mode` ADAPTIVE, FIXED_TIMER ·
  `speed` `1x`, `3x`, `6x`, `max` · `status` QUEUED, RUNNING, COMPLETED, FAILED.
- `vehicle_mix` is optional; shares are >= 0 and sum to 1 (±0.001).
- Scenario `duration_sec` 60–7200. Incident `duration_sec` 10–3600 and it starts inside the scenario.
- Incident types: LANE_CLOSURE (`lane_index`, 0 = kerb lane), ROAD_BLOCKAGE, DEMAND_SURGE (`severity` = multiplier,
  above 1 up to 10), SPEED_RESTRICTION (`severity` = km/h, 5–50), EMERGENCY_VEHICLE. `target_edge_id` is a
  lane's `edge` in the geometry.
- A live incident starts at once; `start_at_sec` in the response is provisional until `applied_at` is set.

### Example responses
```json
// GET /networks (one item)
{"id":2,"name":"synchro_town","title":"synthetic corridor with every Tier-1 road feature","simulatable":true,
 "junction_names":["Bazaar Chowk","School Chowk","Mall Chowk","Masjid T-junction"],
 "center":[700.0,301.6],"bounds":[-5.53,-5.0,1405.53,608.2]}

// POST /runs
{"run_id":3,"status":"QUEUED"}

// GET /runs/3
{"id":3,"scenario_id":14,"scenario_name":"handoff example","network_id":2,"network_name":"synchro_town",
 "control_mode":"ADAPTIVE","status":"COMPLETED","speed":"max","paused":false,"sim_time_sec":600,"duration_sec":600,
 "error_message":null,"created_at":"2026-12-02T15:03:19.409313Z","started_at":"2026-12-02T15:03:22.148851Z",
 "ended_at":"2026-12-02T15:03:37.752605Z",
 "summary":{"avg_waiting_time_sec":22.42,"avg_queue_length":6.07,"max_queue_length":28,
            "avg_travel_time_sec":141.21,"throughput_veh":2622,"vehicles_completed":437,"duration_sec":600}}

// POST /runs/3/incidents
{"id":1,"run_id":3,"type":"LANE_CLOSURE","target_edge_id":"eb_j2_u","start_at_sec":31,"duration_sec":60,
 "severity":1.0,"lane_index":0,"applied_at":null,"cleared_at":null,"rejected_reason":null}

// GET /runs/3/decisions?limit=1   (junction_id is the database id)
{"items":[{"sim_time_sec":5,"junction_id":2,"action":"EXTEND","from_phase":0,"to_phase":0,"green_sec":5.0,
           "reason":"EXTEND E–W +5 s: queue 0 veh vs 0 (score 0.0 vs 0.0) on N–S"}],"total":378,"limit":1,"offset":0}

// GET /results/3/compare  -> 202
{"run_id":4,"status":"RUNNING","detail":"The comparison run is still in progress"}

// GET /results/3/compare  -> 200   (here the adaptive run had a live lane closure, the baseline did not)
{"comparison_id":2,"scenario_id":14,"network":"synchro_town","scenario":"RUSH_HOUR","adaptive_run_id":3,"baseline_run_id":4,
 "fixed":{"avg_waiting_time_sec":56.24,"avg_queue_length":13.83,"max_queue_length":61,"avg_travel_time_sec":181.93,
          "throughput_veh":2094,"vehicles_completed":349,"duration_sec":600},
 "adaptive":{"avg_waiting_time_sec":21.63,"avg_queue_length":6.1,"max_queue_length":21,"avg_travel_time_sec":139.54,
             "throughput_veh":2610,"vehicles_completed":435,"duration_sec":600},
 "change_pct":{"waiting_time":-61.54,"queue":-55.89,"max_queue":-65.57,"travel_time":-23.3,"throughput":24.64},
 "incidents_differ":true,"created_at":"2026-12-02T15:06:35.286765Z"}
```
Compare rules: call it with either run of the pair. If the other mode has not run, ADMIN and ANALYST start it
automatically (poll while 202; stop polling on any other status); a VIEWER gets 404. When
`incidents_differ` is true, **show a warning**: the two runs did not face the same incidents.
`change_pct` values can be `null`. `throughput_veh` in a summary is vehicles per hour.

## 5. Live stream

`WS /ws/runs/{id}?token=<JWT>` (also `/api/ws/runs/{id}`). All roles. The client sends nothing.

On connect you get `status`, then the latest `snapshot` if the run is live. A finished run gets `status` and
`run_end`. The socket closes after `run_end`. Close codes: **1000** finished, **4401** bad token,
**4404** unknown run. Earlier decisions and incidents are not replayed; load them with the GET endpoints.

One real example of each type:
```json
{"type":"status","run_id":3,"status":"QUEUED","speed":"6x","paused":false,"t":0}

{"type":"snapshot","t":15.0,
 "vehicles":[["veh00001",1263.67,294.2,270.0,"motorcycle",11.46,false],["veh00002",1098.4,159.99,0.0,"car",12.94,false]],
 "signals":{"J1":{"phase":"E–W","stage":"G","elapsed":15.0},"J2":{"phase":"E–W","stage":"G","elapsed":15.0}},
 "queues":{"J1":{"E":0,"N":0,"S":0,"W":0},"J2":{"E":0,"N":0,"S":0,"W":0,"P":0}},
 "kpis":{"avg_wait":0.0,"queued":0,"throughput_vph":0,"vehicles":13}}

{"type":"decision","t":20,"junction":"Mall Chowk","tls_id":"J3","action":"SWITCH","to":"N–S",
 "reason":"SWITCH → N–S: queue 0 veh vs 0 on E–W (score 1.6 vs 0.8)"}

{"type":"metrics","t":10,"samples":[{"sim_time_sec":10,"tls_id":"J1","queue_length":0,"avg_waiting_time_sec":0.0,"throughput_veh":0}]}

{"type":"incident","t":35.0,"id":1,"incident_type":"LANE_CLOSURE","state":"applied","edge":"eb_j2_u"}

{"type":"run_end","status":"COMPLETED","summary":{"avg_waiting_time_sec":22.42,"avg_queue_length":6.07,"max_queue_length":28,
 "avg_travel_time_sec":141.21,"throughput_veh":2622,"vehicles_completed":437,"duration_sec":600}}
```
Variants (shapes from the code, not captured above):
```json
{"type":"incident","t":95.0,"id":1,"incident_type":"LANE_CLOSURE","state":"cleared","edge":"eb_j2_u"}
{"type":"incident","t":40.0,"id":2,"state":"rejected","reason":"..."}
{"type":"run_end","status":"FAILED","summary":null,"error":"Stopped by user"}
```
- `vehicles`: `[id, x, y, angleDeg, type, speed_mps, braking]`. Types: car, motorcycle, rickshaw, wagon, bus,
  truck, ambulance.
- `signals[tls].stage`: `G`, `Y` or `R` (all-red). `phase` is a name from `geometry.tls[].phases`.
- `queues[tls]`: vehicles per approach; `P` is waiting pedestrians (not vehicles).
- `status` messages follow every pause, resume and speed change.
- At most 10 snapshots per second. At `max` speed, `t` jumps between snapshots.
- A slow client loses old snapshots and metrics first, then decisions; never incidents, status or run_end.

## 6. Geometry payload

`GET /networks/{id}/geometry`, trimmed to one entry per list:
```json
{"bounds":[-5.53,-5.0,1405.53,608.2],
 "lanes":[{"id":"eb_j1_sa_0","edge":"eb_j1_sa","shape":[[310.51,305.69],[311.8,305.8],[380.67,305.8]],
           "width":3.2,"allow":["bicycle","bus","passenger","..."],"speed":13.89,"name":"Main Boulevard",
           "one_way":false,"school_zone":false}],
 "junctions":[{"id":"J1","shape":[[293.6,286.1],[303.2,286.1],[304.15,287.93]],"tls_id":"J1","name":"Bazaar Chowk"}],
 "tls":[{"id":"J1","name":"Bazaar Chowk",
         "heads":[{"x":311.36,"y":294.24,"angle":270.0,"approach":"E","link_indices":[3,4,5,6]}],
         "phases":[{"name":"E–W","approaches":["E","W"],"link_indices":[3,4,5,6,10,11,12,13]}]}],
 "crossings":[{"shape":[[703.2,289.93],[696.8,289.93]],"width":4.0}],
 "bus_stops":[{"id":"ws_eb","lane":"eb_sa_sb_0","start":100.0,"end":120.0,"name":"Wagon stop (eastbound)"}],
 "school_zone":["j2s_in"],"one_way":["j3n_in"],"polygons":[]}
```
- Same coordinates as the stream: metres, x east, y north. In Three.js map `(x, y)` to `(x, 0, -y)`.
- Angles are degrees **clockwise from north** (heads and vehicles).
- A vehicle position is the middle of its **front bumper**; draw the body behind it.
- Left-hand traffic is already in the lane shapes; do not mirror anything.
- To light a head: find the phase named `signals[tls].phase`. A head whose `approach` is in that phase shows
  the `stage` colour; every other head is red.
- `allow` is long (SUMO vehicle classes); use it only to spot footpaths and restricted lanes.

## 7. TypeScript types

The schema is at `/openapi.json`. With the API running:
```powershell
cd frontend
npx --yes openapi-typescript@7 http://localhost:8000/openapi.json -o src/api/schema.d.ts
```
Checked with openapi-typescript 7.13.0: it generates without errors. WebSocket messages are **not** in the
OpenAPI document; write those types by hand from section 5.

## Web app (M4)
With the API running, in another window from the repository root:
```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
```
Sign in with the demo accounts of section 2. Details, environment variables and tests: `frontend/README.md`.
Screens to capture for the report: `docs/screenshots/CHECKLIST.md`. The 3D view (M5) plugs into
`frontend/src/map/viewModes.ts`.

## 8. What is done
Simulation core and CLI (M1), coordination, incidents, pre-emption and Murree Road (M2); database, JWT and
roles, REST API, worker processes, persistence, live stream, geometry (M3); web app with a 2D live view (M4).

## 8b. Changes since the last phase (December 2026)
The numbers of every change are in `docs/design-changes.md` (rows 83 to 123); bugs found on the way are in
`docs/debugging-log.md` (BUG-016 to BUG-034).
- **synchro_town:** signals 110 m apart; turning movements (60/20/17/3 % straight/left/right/U-turn); free left turn
  from the kerb lane; 3 offices and 3 schools with car parks (`network.json` `places`, geometry `places`); arrival rates
  x0.55; no vehicle teleported (`time-to-teleport -1`). Other maps are unchanged.
- **Time of day:** every scenario and run has `start_time` (default `08:00`) and `weather_setting`; demand follows the
  hour table in `backend/synchro/demand_profile.py` (the only place the hours are written); an adaptive run uses the
  fixed timer while demand is low (`mode_schedule`, `events` of `GET /runs/{id}`).
- **Weather is not an incident:** a scenario setting (clear, rain, smog, rain then clears, random) planned into
  `weather_periods` stored with the run; speed factor 0.7 rain / 0.6 smog applied in SUMO by `set_slow_zone`.
- **Incidents:** road works replace road closure (one lane, 40 to 80 m); breakdown, accident, rain; automatic schedule
  6 to 8 an hour, at least 3 min apart, at most 2 blocking at once; with Automatic incidents on, live accidents between
  real vehicles, likelier where the camera looks; an ambulance is sent to every accident after 90 s
  (`backend/synchro/response_config.py`). Impact figures (5 min before, during, 5 min after) are stored per incident.
- **New endpoints (29 in all):** `GET /runs/options` (incidents per hour), `PUT /runs/{id}/view` (camera circle).
  `POST /runs` also takes `auto_incidents`, `weather`, `coordination_enabled` (locked to the mode: 422 if it disagrees).
  `RunOut` has `start_time`, `weather_setting`, `weather_periods`, `mode_schedule`, `events`; `RunSummary` has
  `vehicles_entered`, `vehicles_on_map`, `vehicles_towed`. Migrations 0002 to 0006.
- **Run events** (`events`): `CONTROL_MODE`, `ROAD_WORKS`, `ACCIDENT` (with `in_view`), `AMBULANCE_DISPATCHED /
  STARTED / ARRIVED / DEPARTED` (dispatch point, exit), `INCIDENT_FAILED` (a refused command; the run goes on).
- **3D view:** map only plus a clock; day, dusk and night looks; rain, smog, road works, surge tint, clickable places,
  full-screen icon. The login page has a slowly panning 3D backdrop (still with reduced motion).
- **Analysis commands:** `python -m synchro.runtime.feature_analysis` (F2, F3, F4 tables), `scripts/compare_by_hour.py`
  (fixed against adaptive at 08:00 and 17:00; table in `docs/analysis/optimised-baseline.md`).

## 9. Known issues and limitations
- **Junction collisions:** every connection of synchro_town makes give-way cars wait at the stop line (`contPos=0`) and a
  left turn over the school crossing obeys its signal (BUG-033, BUG-034). SUMO logged 0 collisions in 24 plain runs at
  08:00 and in 18 of the 20 matrix runs. In runs with live accidents SUMO still logs one: at 08:00 it is the staged
  crash itself (follower into leader, logged two seconds later); at 17:00 it was an ambulance crossing in front of a
  waiting car (gap -5.67 m), cause not fixed. The 3D view draws long vehicles along their path (`bodyAngle.ts`); drawn
  rectangles of 10 m buses on tight junction turns can still overlap by 0.1 to 0.2 m (4 pairs in 16 runs measured).
- **Heavy mornings:** at 08:00 the school and office arrivals make traffic slow (adaptive 27 s, fixed 50 s average
  wait over an hour); with the default `time-to-teleport -1` a jam never clears by teleporting.
- **Live accidents** depend on where a viewer looks, so a run with Automatic incidents on is not exactly repeatable
  and two runs of one scenario are not a fair comparison. Turn Automatic incidents off to compare controllers.
- Ambulances wait in the queue behind a wreck on a one-lane road; they never drive through other vehicles. SUMO cannot
  make them pass here: the road has one car lane and no shoulder (cars cannot pull aside) and the opposite lane is not
  linked as an opposite lane (the in and out edges differ in length). `scripts/ambulance_queue_log.py` logs the queue.
- A worker that dies without a final event (run 23: only "TraCI requested termination") is now recorded with its exit
  code and last event. It was not reproduced: no early termination in 60+ runs; an outside kill fits the log.
- SUMO prints "Vehicle ... aborts stop" when road-works markers are removed: harmless.
- **No polygons:** no built network has a `.poly.xml`, so `polygons` is always `[]`. Buildings, parks and water
  need either decorative placement in the frontend or a backend task to add the files (then delete
  `geometry.json` so it is rebuilt). `murree_road` also has no crossings.
- `murree_road` is a **synthetic fallback** layout, not the real map; see `sumo/networks/murree_road/README.md`.
- Adaptive control does not always beat a well-optimised fixed plan: it is at least 20 % better in 3 of 6 cases (rerun 2026-12-09)
  tested. Do not claim more in the UI. See `docs/analysis/optimised-baseline.md`.
- Imported networks can be listed and drawn but **not simulated** (`simulatable: false`).
- One API process only; runs in progress are marked FAILED if the API restarts.
- Login throttling is kept in memory: it resets on restart and is per process.
- No token refresh, logout list or password change.
- A stopped run is `FAILED` with `error_message` "Stopped by user" and has no summary.
- `GET /runs/{id}` progress (`sim_time_sec`) is up to a second old; use the stream for live time.
- Developed on Windows 11; the tests and the Docker stack also pass on Linux. The CI workflow has not run on GitHub yet.
- Full stack without installing anything but Docker: `docker compose up --build` (see `docs/report/user-manual.md`).

## 10. Tests
Inside `backend\` with the database up: `pytest` (needs SUMO) or `pytest -m "not sumo"`. They use a separate
database, `synchro_test`, in the same container and never touch your data.

## Verified on Laiba's laptop: date ____  [ ]
