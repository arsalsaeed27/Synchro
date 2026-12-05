# SYNCHRO web app

React 18, Vite, strict TypeScript, Tailwind, TanStack Query, Zustand, Konva, Recharts.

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

| Variable            | Default | Meaning                                                                                                                                                                                                       |
| ------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `VITE_API_BASE_URL` | empty   | Where the API is. Empty means the same origin: the dev server proxies `/api` and `/ws` to `http://localhost:8000`. If set (e.g. `http://localhost:8000`), add the app origin to the backend's `CORS_ORIGINS`. |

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
| `npm run gen:api`   | regenerate `src/api/schema.d.ts`                   |
| `npm run format`    | Prettier                                           |

## API types

With the API running, `npm run gen:api` reads `http://localhost:8000/openapi.json` and rewrites
`src/api/schema.d.ts` (committed; do not edit). `src/api/types.ts` gives the names the app uses.
Run `npm run typecheck` afterwards. WebSocket messages are not in OpenAPI: they are hand-written in
`src/live/messages.ts` with run-time checks in `src/live/parse.ts`; change both together.

## Tests

`npm test` needs no backend: MSW answers the HTTP calls and a hand-driven fake replaces the WebSocket.
The Konva canvas is stubbed (jsdom has none), so how the map looks is **not** covered by tests; its pure
logic (projection, interpolation, colours) is. An HTTP call without a mock handler fails the test.

## Layout

```
src/api/        generated types, fetch client, errors, session, query hooks
src/live/       stream messages and parser, store and reducer, reconnecting socket
src/map/        2D view (Konva) and the ViewMode list; M5 adds "3D" there
src/lib/        pure logic: validation, run status, comparison, formatting
src/components/ shared UI
src/pages/      one file per page (live/ for the monitor)
src/test/       tests and mocks
```

To add the 3D view, add an entry to `VIEW_MODES` in `src/map/viewModes.ts` with a component taking
`ViewProps`. It reads vehicles and signals from `useLive.getState()` in its own animation loop, as the 2D view does.
