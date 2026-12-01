# Architecture (from the approved Phase 2 design)

Diagrams: `docs/phase2/diagrams/` (PNG + PlantUML). Names below are binding.

## 1. Domain model — 15 entities, 6 enums (SQLAlchemy, `synchro/domain/`)

Enums (`enums.py`, `enum.StrEnum`):
- `Role`: ADMIN, ANALYST, VIEWER
- `ControlMode`: ADAPTIVE, FIXED_TIMER
- `RunStatus`: QUEUED, RUNNING, COMPLETED, FAILED
- `DemandType`: ROUTINE, RUSH_HOUR, SCHOOL_DISMISSAL, UNEVEN
- `IncidentType`: LANE_CLOSURE, ROAD_BLOCKAGE, DEMAND_SURGE, EMERGENCY_VEHICLE
- `DetectorType`: E1, E2

Entities (attributes; every entity has `id: int` PK unless noted):
| Entity | Attributes | Relationships |
|---|---|---|
| User | username (unique), password_hash, role: Role, created_at | creates 0..* Scenario; starts 0..* SimulationRun |
| RoadNetwork | name, net_file_path | composes 1..* Junction, 0..* RoadLink |
| Junction | sumo_tls_id, name | composes 2..4 Approach, 1 SignalPlan |
| RoadLink | sumo_edge_id, length_m, capacity_veh | from 1 Junction, to 1 Junction |
| Approach | direction, lanes, capacity_vph | composes 1..* Detector |
| Detector | sumo_detector_id, type: DetectorType | |
| SignalPlan | cycle_length_sec | composes 2..* SignalPhase |
| SignalPhase | index, state_string, min_green_sec, max_green_sec | |
| Scenario | name, demand_type, duration_sec, random_seed, coordination_enabled, vehicle_mix (JSON dict[str,float]), route_file_path | uses 1 RoadNetwork; 0..* scheduled Incident |
| SimulationRun | control_mode, status, started_at, ended_at? | executes 1 Scenario; composes MetricSnapshot*, PhaseDecisionLog*, RunSummary 0..1; 0..* live Incident |
| MetricSnapshot | sim_time_sec, junction_id, queue_length, avg_waiting_time_sec, throughput_veh | (no own id needed beyond PK) |
| PhaseDecisionLog | sim_time_sec, junction_id, from_phase, to_phase, green_sec, reason | |
| RunSummary | avg_waiting_time_sec, avg_queue_length, max_queue_length, avg_travel_time_sec, throughput_veh | |
| Incident | type: IncidentType, target_edge_id, start_at_sec, duration_sec, severity, cleared_at? | {xor} belongs to a Scenario (scheduled) or a SimulationRun (live) |
| ComparisonResult | waiting_time_change_pct, queue_change_pct, travel_time_change_pct, throughput_change_pct, created_at | adaptive_run → SimulationRun, baseline_run → SimulationRun |

Python attribute names are snake_case versions of the diagram names (`passwordHash` → `password_hash`).

## 2. Value objects (`domain/value_objects.py`, frozen dataclasses — immutable)
- `TimingLimits(min_green=10, max_green=60, yellow=3, all_red=2, decision_interval=5, extend_step=5)`
- `JunctionState(tls_id, queues: Mapping[str,int], waits: Mapping[str,float], arrivals: Mapping[str,int], current_phase: int, elapsed_green_sec: float)` — use `MappingProxyType`/tuples so contents are immutable too.
- `PhaseCommand(action: Literal["EXTEND","SWITCH","HOLD"], target_phase: int, duration_sec: int, reason: str)`
- `NetworkState(link_occupancy: Mapping[str,float])`
- `Snapshot`/`VehicleFrame` for the live stream (see FRONTEND.md).

## 3. Simulation and control layer (`sim/`, `control/`, `runtime/`)
| Class | Kind | Key members |
|---|---|---|
| SimulationManager | singleton | `get_instance()`, `launch(run)`, `stop(run_id)`, `enqueue_incident(run_id, incident)`; `max_concurrent=4`; owns worker processes + queues |
| SimulationRunner | runs in worker process | `execute()`, `enqueue_incident(i)`; `decision_interval_sec=5`; `incident_queue`; notifies listeners |
| TrafficSimulator | Protocol (interface) | `start(cfg)`, `step()`, `read_junction_state(tls_id)`, `set_phase(tls_id, index)`, `close_lane(lane_id)`, `set_edge_speed(edge_id, v)`, `add_vehicles(route_id, n, vtype)`, `vehicle_frames()`, `close()` |
| SumoTraciAdapter | implements TrafficSimulator | `port` (8813 + worker index), `use_libsumo`; the ONLY class that imports traci |
| SignalController | ABC | `@abstractmethod decide(state, t) -> PhaseCommand` |
| AdaptiveController | SignalController | `decide`, `preempt(approach) -> PhaseCommand`, `_score_phases(state, factors)`; `extend_step_sec=5`, weights |
| FixedTimerController | SignalController | `decide`; holds a SignalPlan |
| ControllerFactory | factory | `create(mode, junction) -> SignalController` |
| SafetyGuard | stateless rules | `enforce(cmd, state) -> PhaseCommand` |
| CoordinationModule | | `adjust_scores(scores, net: NetworkState)`, `green_wave_offset(tls_id)`; `spillback_threshold=0.85` |
| IncidentManager | | `apply_pending(queue, sim)`, `clear_expired(t, sim)`, `get_capacity_factors(tls_id)`, `emergency_approach(tls_id) -> str | None` |
| DemandGenerator | | `generate_routes(scenario) -> Path` |
| RunEventListener | ABC (Observer) | `on_step(snapshot)`, `on_run_end(summary)`; plus `on_decision(log)`, `on_incident(evt)` |
| MetricsCollector | listener | buffers, `bulk_insert` every 10 sim-seconds |
| LiveStreamBroadcaster | lives in API process | `subscribe(run_id, ws)`; drains the worker's event queue and fans out over WebSockets |

## 4. Application layer (`api/routers`, `services`, `repositories`, `security`)
Routers → Services → Repositories. Routers never touch repositories or the control layer directly.

Repositories: generic `BaseRepository[T]` with `get(id)`, `add(e)`, `list(filter)`, `delete(id)`; subclasses
`UserRepository.find_by_username`, `NetworkRepository`, `ScenarioRepository`, `RunRepository.find_baseline(scenario_id, seed)`,
`MetricRepository.bulk_insert`, `IncidentRepository`, `ComparisonRepository`.

Services: `AuthService.authenticate`, `UserService.create/assign_role`, `NetworkService.import_network/list/get_geometry`,
`ScenarioService.create(+validate)`, `SimulationService.start_run/stop_run`, `IncidentService.inject/clear`,
`AnalyticsService.compare/get_comparison`, `ReportExporter.to_csv/to_pdf`.

Security: `TokenService` (JWT HS256, 60 min), `PasswordHasher` (bcrypt via pwdlib), `RoleChecker.require(roles)` as a
FastAPI dependency on every route except `/auth/login`.

### Endpoints (base `/api`)
| Method + path | Roles | Success | Errors |
|---|---|---|---|
| POST /auth/login | public | 200 {access_token} | 401 (same message for unknown user and wrong password) |
| GET /auth/me | all | 200 | 401 |
| GET /users · POST /users | ADMIN | 200 · 201 | 401, 403, 422, 409 (username taken) |
| PATCH /users/{id}/role · DELETE /users/{id} | ADMIN | 200 · 204 | 401, 403, 404 |
| GET /networks · GET /networks/{id} | all | 200 | 401, 404 |
| POST /networks (import .net.xml + optional .poly.xml) | ADMIN | 201 | 401, 403, 422 |
| GET /networks/{id}/geometry | all | 200 (cached JSON, see FRONTEND.md) | 401, 404 |
| GET /scenarios · GET /scenarios/{id} | all | 200 | 401, 404 |
| POST /scenarios · DELETE /scenarios/{id} | ADMIN, ANALYST | 201 · 204 | 401, 403, 422 |
| POST /runs {scenario_id, mode, speed} | ADMIN, ANALYST | **202** {run_id} (status QUEUED) | 401, 403, 404, 422, 429 (4 runs active) |
| GET /runs · GET /runs/{id} | all | 200 | 401, 404 |
| DELETE /runs/{id} (stop) | ADMIN, ANALYST | 202 | 401, 403, 404, 409 (not running) |
| WS /ws/runs/{id}?token=JWT | all | stream | close 4401 bad token, 4404 unknown run |
| POST /runs/{id}/incidents | ADMIN, ANALYST | 201 | 401, 403, **409** (run not RUNNING), **422** (target not in network / bad params) |
| DELETE /incidents/{id} (clear) | ADMIN, ANALYST | 202 | 401, 403, 404, 409 |
| GET /results/{run_id}/compare | all | 200 ComparisonResult · **202** baseline started (ADMIN/ANALYST) | 401, 404 (no baseline and caller is VIEWER) |
| GET /results/{comparison_id}/export?format=csv\|pdf | all | 200 file | 401, 404, 422 |

## 5. Exception hierarchy (`synchro/errors.py`) → HTTP mapping (`api/error_handlers.py`)
```
SynchroError
├── DomainValidationError        → 422
├── NotFoundError                → 404
├── ConflictError                → 409
│   ├── RunNotActiveError        → 409
│   └── UsernameTakenError       → 409
├── CapacityExceededError        → 429  (too many concurrent runs)
├── AuthError                    → 401
├── PermissionDeniedError        → 403
├── InvalidTargetError (DomainValidationError) → 422
└── SimulationError              → 500 (run marked FAILED)
    ├── SumoStartError
    └── TraciConnectionError     (one reconnect attempt, then FAILED)
```
Every error response body: `{"error": "<ClassName>", "message": "<human text>", "run_id"?: int}`.
