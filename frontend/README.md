# SYNCHRO web app

React 18, Vite, strict TypeScript, Tailwind, TanStack Query, Zustand, Konva, Recharts, React Three Fiber.

## Install and run

Node 20 or newer. The API must be running (see `../HANDOFF.md`).

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
```

Sign in as `admin`, `analyst` or `viewer`; passwords are the `SEED_*` values in `backend/.env.example`.

## Environment

Optional `frontend/.env.local` (see `.env.example`):

| Variable              | Default                 | Meaning                                                                                                                                                                                                       |
| --------------------- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SYNCHRO_API` (shell) | `http://localhost:8000` | Where the dev server proxies to, if the API is on another port.                                                                                                                                               |
| `VITE_API_BASE_URL`   | empty                   | Where the API is. Empty means the same origin: the dev server proxies `/api` and `/ws` to `http://localhost:8000`. If set (e.g. `http://localhost:8000`), add the app origin to the backend's `CORS_ORIGINS`. |

`npm run build` writes `dist/`. A server hosting it must proxy `/api` and `/ws` (or set the variable at build
time) and answer unknown paths with `index.html`.

## Scripts

| Script              | What it does                                       |
| ------------------- | -------------------------------------------------- |
| `npm run dev`       | development server                                 |
| `npm run lint`      | ESLint, no warnings allowed                        |
| `npm run typecheck` | `tsc --noEmit`                                     |
| `npm test`          | Vitest once (`npm run test:watch` to keep running) |
| `npm run build`     | type check and production build                    |
| `npm run shots`     | screenshots and frame rates of the 3D view (below) |
| `npm run gen:api`   | regenerate `src/api/schema.d.ts`                   |
| `npm run format`    | Prettier                                           |

## Finding your way on a run's page

Above the view, in 2D and 3D:

- **Places** lists the whole network, each signalised junction and the features this network really has
  (school zone, crossing, wagon stops, one-way and service roads, U-turn slot, median). Open it with Enter or
  the down arrow, move with the arrows, choose with Enter, close with Escape.
- **Back to previous view** returns to where you were before the last jump (one step).
- **+ / −** zoom. Dragging, scrolling and pinching always work; touching the view ends any automatic movement.

Incidents: click one in the **Incidents** panel, or its **Locate** button, to go to it. Locate is disabled when
there is nowhere to go yet (not applied, or no ambulance on the road). Active incidents carry a pulsing ring and
label. In 3D, a new incident is shown once automatically unless **Auto-focus new incidents** is off or you are
dragging; an ambulance is followed.

Code: `src/navigation/` (places, incident locations, viewpoints, auto-focus: all pure and tested).

## 3D view

On a run's page press **3D** (next to 2D). Switching does not touch the run or its stream.

- **Camera:** Overview, Street level, Junction close-up (press again for the next junction), Follow ambulance
  (only while one is on the road). Drag to orbit, right-drag to move, scroll to zoom.
- **Quality:** High or Low, remembered in the browser. Low drops shadows and vehicle detail, places about a
  third of the buildings and trees and renders at pixel ratio 1.
- **No WebGL**, or the graphics context is lost: the page returns to 2D and says why.
- **What is real:** roads, signals, vehicles, incidents and pre-emption come from the geometry and the live
  stream. Buildings, trees and lamps are seeded decoration. Pedestrians show the number waiting and cross on
  WALK; the simulator does not send individual people.

Code: `src/three/`. Pure, tested logic is in `scene/`, `vehicles/fleet.ts`, `cameraPresets.ts` and
`quality.ts`; `components/` only draws. A new vehicle type is one entry in `vehicles/registry.ts`.

### Screenshots and frame rates

With the database and API running (`../HANDOFF.md`):

```powershell
npm run shots                                             # API on :8000
$env:SYNCHRO_API="http://localhost:8010"; npm run shots   # API elsewhere
```

It starts its own dev server on port 5198, signs in (`SYNCHRO_USERNAME` / `SYNCHRO_PASSWORD`, else the analyst in
`backend/.env`), creates a scenario named "3D shots <time>" and runs it on `synchro_town`, and writes PNGs and
`measurements.json` to `docs/screenshots/3d/`. It uses headless Microsoft Edge (`SHOTS_BROWSER=chrome` for
Chrome) and takes about 5 minutes. The section marked SYNTHETIC feeds invented vehicles to test rendering only.

## API types

With the API running, `npm run gen:api` reads `http://localhost:8000/openapi.json` and rewrites
`src/api/schema.d.ts` (committed; do not edit). `src/api/types.ts` gives the names the app uses.
Run `npm run typecheck` afterwards. WebSocket messages are not in OpenAPI: they are hand-written in
`src/live/messages.ts` with run-time checks in `src/live/parse.ts`; change both together.

## Tests

`npm test` needs no backend: MSW answers the HTTP calls and a hand-driven fake replaces the WebSocket.
The Konva canvas is stubbed and no WebGL is used (jsdom has neither), so how the map and the 3D scene
look is **not** covered by tests; their pure logic is. The geometry tests read the committed
`sumo/networks/*/geometry.json`. An HTTP call without a mock handler fails the test.

## Layout

```
src/api/        generated types, fetch client, errors, session, query hooks
src/live/       stream messages and parser, store and reducer, reconnecting socket
src/map/        2D view (Konva), shared interpolation, the ViewMode list
src/three/      3D view (React Three Fiber), loaded on first use
src/lib/        pure logic: validation, run status, comparison, formatting
src/components/ shared UI
src/pages/      one file per page (live/ for the monitor)
src/test/       tests and mocks
```
