# SYNCHRO: Smart Traffic Management and Optimization Simulator

Adaptive, coordinated traffic-signal control simulated with Eclipse SUMO on Rawalpindi/Islamabad-style roads
(left-hand traffic) and compared with fixed-timer signals, through a web application with 2D and 3D live views.

- Adaptive controller with a safety guard (minimum and maximum green, yellow, all-red, pedestrian maximum wait),
  coordination between junctions and ambulance pre-emption.
- Five kinds of incident, injected or scheduled; every decision stored with its reason.
- FastAPI backend with roles, PostgreSQL, one process per simulation, live WebSocket stream.
- React web app: scenarios, live monitoring, results and comparison.

**Results, honestly:** against an untuned fixed timer, average waiting time falls by 59–81 % in the six cases
measured. Against fixed plans optimised from the same demand it is at least 20 % better in only 3 of 6.
See [the baseline analysis](docs/analysis/optimised-baseline.md) and [limitations](docs/report/limitations.md).

## Screenshots
| | |
|---|---|
| ![Rush hour overview](docs/screenshots/3d/02-rush-hour-overview.png) | ![Junction close-up](docs/screenshots/3d/04-preset-junction-school-chowk.png) |
| ![Ambulance pre-emption](docs/screenshots/3d/07-ambulance-preemption.png) | ![Lane closure](docs/screenshots/3d/05-lane-closure-cones.png) |

The pages still to capture for the report are listed in [the checklist](docs/screenshots/CHECKLIST.md).

## Quick start with Docker
```powershell
Copy-Item db.env.example db.env
Copy-Item backend\.env.example backend\.env   # then set JWT_SECRET to 32+ random characters
docker compose up --build -d
```
Open http://localhost:8080 and sign in as `analyst` (passwords: `SEED_*` values in `backend\.env`).

## Quick start locally (Windows)
Needs Docker Desktop, Python 3.12, Node 20+ and SUMO 1.28. After the one-time installation in the
[user manual](docs/report/user-manual.md):
```powershell
scripts\start-demo.cmd
```

## Layout
```
backend/    FastAPI app, controllers, simulation runtime, CLI, tests
frontend/   React app (2D Konva and 3D Three.js views), tests
sumo/       network builders and the built networks
docker/     api and web images, Nginx configuration
scripts/    start-demo.cmd, demo_flow.py (end-to-end check), baseline analysis
docs/       specifications, design, results, report material
```

## Documents
- [HANDOFF.md](HANDOFF.md): endpoints, WebSocket protocol, geometry
- [backend/README.md](backend/README.md) · [frontend/README.md](frontend/README.md)
- Specifications: [docs/spec/](docs/spec/) · approved design: [docs/phase2/](docs/phase2/)
- Report material: [user manual](docs/report/user-manual.md), [test cases](docs/report/test-cases.md),
  [changes since Phase 2](docs/report/changes-since-phase2.md), [concepts](docs/report/sc-concepts-summary.md),
  [limitations](docs/report/limitations.md), [quality numbers](docs/results/final-quality.md)
- Process: [debugging log](docs/debugging-log.md), [design changes](docs/design-changes.md),
  [demo script](docs/process/demo-script.md)

## Team
- Arsal Saeed (M0–M3: simulation and backend)
- Laiba Rehman (M4–M7: frontend and delivery)
