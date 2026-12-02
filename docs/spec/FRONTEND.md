# Frontend specification

Visual references (match these):
- `docs/reference/synchro-3d-prototype.html` — the 3D Live Monitor look (open in Chrome). Its JavaScript traffic is a
  toy; in the real app every vehicle and signal comes from SUMO over the WebSocket.
- UI mockups (Live Monitor, Results, Scenario Builder, Login): https://claude.ai/artifact/PNWdcHHFiZZsD9UYgMn92b

## Design tokens (Tailwind theme)
bg `#0E1116` · header `#12161C` · panel `#161B22` · raised `#1F252D` · border `#262D36` · text `#E6EDF3` ·
muted `#9AA4B2` · accent (amber) `#F2A93B` · good `#3FB950`/`#56D364` · bad `#F85149`/`#FF7B72` · info `#79C0FF`.
Headings: Space Grotesk 600/700. Body: Inter 400/500/600. Radius 8–12 px. Buttons ≥ 44 px high. Dark theme only.
Red/amber/green are reserved for traffic state.

## Pages and roles
| Page | Route | Roles | Content |
|---|---|---|---|
| Login | /login | public | split layout (pitch + form), 401 message, demo-account hint |
| Dashboard | / | all | KPIs of latest comparison, recent runs, quick "New scenario", network cards |
| Scenario Builder | /scenarios/new, /scenarios | ADMIN, ANALYST (VIEWER read-only list) | network cards, demand preset cards, duration, seed, demand level, vehicle-mix sliders (sum 100 %), coordination + wagon-stop toggles, summary panel, "Save and run adaptive", "Run both and compare" |
| Live Monitor | /runs/:id | all (incident panel hidden for VIEWER) | 3D view + overlay panels (below) |
| Results (data shape: ARCHITECTURE.md "Comparison results JSON") | /results/:runId | all | headline % card, KPI change cards, per-junction bars (fixed vs adaptive), queue-over-time line chart, incident list, recent runs, CSV/PDF export; 202 → "baseline running" state with polling |
| Admin · Users | /admin/users | ADMIN | list, create, change role, delete |
| Admin · Networks | /admin/networks | ADMIN | list, import .net.xml (+ .poly.xml) |

API client: typed (`src/api/`), Axios with the JWT in an interceptor; 401 → redirect to /login; error toasts use the
`{error, message}` body. TanStack Query for REST, Zustand store for the live run.

## Live Monitor (the demo screen)
Full-viewport 3D canvas; translucent panels on top (as in the prototype):
- Top bar: run name, network, scenario, seed, status pill, sim clock, speed select (1×/3×/6×), Stop.
- Left: live KPIs (avg wait, queued now, throughput, vehicles); signal list (per junction: phase, stage, seconds);
  Konva **minimap** of the corridor with vehicles as dots and the camera frustum.
- Right: incident panel (Lane closure, Road blockage, Speed restriction, Demand surge, Emergency vehicle; road
  select from geometry; duration) and the **controller decision feed** (time · junction · action · reason, colour
  by action). An incident that would change the same lane setting as an active one is refused (409). While a
  junction is pre-empted for an ambulance, pedestrians there may wait longer than usual.
- Bottom: camera presets (Overview, each junction close-up, Follow ambulance), Adaptive/Fixed label (read-only —
  mode is chosen when the run starts).
- Bottom-left: queue-length-over-time chart (Recharts, last 10 min).
- Reconnect with backoff (1 s, 2 s, 4 s … max 15 s) and a "reconnecting" banner.

## 3D view (`src/three/`, React Three Fiber)
- Load `GET /networks/{id}/geometry` once. Coordinates are SUMO metres (x east, y north) → Three.js (x, z = −y).
- Roads: one ribbon mesh per lane from its shape + width (asphalt), junction polygons, dashed lane lines between
  same-direction lanes, solid edge lines, stop lines at signals, zebra crossings where `crossings` exist,
  green median strips where the geometry has them. Merge static geometry (BufferGeometryUtils) for performance.
- Buildings: OSM polygons extruded (height from tag, else deterministic 6–16 m from the polygon id), facade texture
  with windows, coloured shop-sign strip at street level, rooftop water tanks. Parks: grass + instanced low-poly
  trees. Synthetic networks: procedural buildings and trees along edges, seeded and deterministic.
- Vehicles: one `InstancedMesh` per vehicle type (car, motorcycle, rickshaw, wagon, bus, truck, ambulance),
  low-poly like the prototype; colour per instance; brake lights when decelerating or stopped; ambulance light bar
  flashes red/blue. Positions **interpolated** between the last two snapshots (render ~120 ms behind live) so motion
  is smooth at 60 fps; vehicles appear/disappear cleanly.
- Signals: a pole + 3-lamp head per approach from `tls.heads`, lamps lit from the live signal state.
- Lighting: hemisphere + directional sun with soft shadows (static scene casts, vehicles cast), light fog, sky colour.
- Camera: orbit (drag), zoom (wheel), presets; follow mode tracks a vehicle id.
- Performance target: ≥ 50 fps with 400 vehicles on the demo laptop; adaptive pixel ratio if fps drops.

## Geometry endpoint payload (`GET /networks/{id}/geometry`)
```json
{ "bounds": [minX, minY, maxX, maxY],
  "lanes": [{"id": "e1_0", "edge": "e1", "shape": [[x,y],...], "width": 3.2, "allow": ["passenger", ...], "speed": 13.9}],
  "junctions": [{"id": "J2", "shape": [[x,y],...], "tls_id": "J2", "name": "Chandni Chowk"}],
  "tls": [{"id": "J2", "name": "Chandni Chowk", "heads": [{"x": 0, "y": 0, "angle": 90, "approach": "W", "link_indices": [0,1]}]}],
  "crossings": [{"shape": [[x,y],...], "width": 4}],
  "bus_stops": [{"lane": "e3_0", "start": 40, "end": 60}],
  "polygons": [{"type": "building|park|water|parking", "shape": [[x,y],...], "height": 12}] }
```
Generated once per network with sumolib (+ the .poly.xml) and cached as `networks/<name>/geometry.json`.

## Live stream protocol (`WS /ws/runs/{id}?token=…`, JSON)
```json
{"type":"snapshot","t":742.0,
 "vehicles":[["veh12",x,y,angleDeg,"car",speed,braking], ...],
 "signals":{"J2":{"phase":"EW","stage":"G","elapsed":14.0}},
 "queues":{"J2":{"W":6,"E":2,"N":11,"S":0}},
 "kpis":{"avg_wait":38.2,"queued":41,"throughput_vph":2310,"vehicles":412}}
{"type":"decision","t":740.0,"junction":"Chandni Chowk","action":"SWITCH","to":"N–S","reason":"side-road queue 14 veh vs 3"}
{"type":"incident","t":735.0,"id":7,"incident_type":"LANE_CLOSURE","state":"applied|cleared","edge":"…"}
{"type":"run_end","status":"COMPLETED|FAILED","summary":{…}}
```
Max 10 snapshots/s; vehicles as compact arrays to keep messages small.

Two further message types, and the extra fields of the ones above:
```json
{"type":"status","run_id":5,"status":"QUEUED|RUNNING|COMPLETED|FAILED","speed":"1x","paused":false,"t":40}
{"type":"metrics","t":750,"samples":[{"sim_time_sec":750,"tls_id":"J2","queue_length":9,"avg_waiting_time_sec":21.4,"throughput_veh":6}]}
```
- `decision` also carries `tls_id`. `incident` carries `state` `applied|cleared|rejected`; a rejected one has
  `reason`, and its `incident_type` and `edge` may be absent (take them from the POST response by `id`).
- `run_end` has `summary: null` and an `error` string when the run FAILED or was stopped ("Stopped by user").
- Authentication: the `token` query parameter (browsers cannot set WebSocket headers). Path `/ws/runs/{id}`,
  also served at `/api/ws/runs/{id}`.
- Close codes: 1000 after `run_end`; 4401 missing or invalid token; 4404 unknown run.
- On connect: `status`, then the latest `snapshot` if the run is live. A finished run sends `status`, `run_end`.
  Decisions and incidents from before the connection are not replayed: use `GET /runs/{id}/decisions|incidents`.
- Slow clients never stall the simulation: each viewer has a bounded buffer (100 messages, `STREAM_QUEUE_SIZE`).
  When it is full the oldest `snapshot`/`metrics` is dropped first, then the oldest `decision`; `incident`,
  `status` and `run_end` are never dropped.
