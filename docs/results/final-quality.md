# Final quality numbers

Measured on 2026-12-07, Windows 11, Python 3.12.10, SUMO 1.28.

## Tests

| | Tests | Result | Time |
|---|---|---|---|
| Backend, all (with real SUMO and PostgreSQL) | 524 | all passed | 6 min 49 s |
| Backend on Linux (container, SUMO from pip) | 483 without SUMO + 41 with SUMO | all passed (one test fixed first, BUG-017) | 1 min 52 s + 4 min 14 s |
| Frontend (Vitest) | 268 in 23 files | all passed | |

## Static checks
| Check | Result |
|---|---|
| ruff, black --check | clean |
| mypy --strict (package, tests, scripts, builders, entrypoint) | clean |
| alembic check (models against migration) | no drift |
| ESLint (no warnings allowed), TypeScript strict | clean |
| Frontend production build | succeeds |
| actionlint on the CI workflow | clean |
| Prettier | clean when line endings are ignored; the Windows working copy has CRLF |

## Coverage

### Backend (96 % overall)
| Package | Lines | Branches |
|---|---|---|
| synchro (config, CLI, errors, ids) | 90 % | 78 % |
| synchro/api | 98 % | 84 % |
| synchro/control | 99 % | 94 % |
| synchro/domain | 99 % | 97 % |
| synchro/repositories | 100 % | 80 % |
| synchro/runtime | 97 % | 92 % |
| synchro/security | 99 % | 91 % |
| synchro/services | 98 % | 91 % |
| synchro/sim | 95 % | 89 % |

### Frontend (61 % of lines overall)
| Folder | Lines | Branches |
|---|---|---|
| src/api | 85 % | 86 % |
| src/components | 89 % | 85 % |
| src/lib | 89 % | 93 % |
| src/live | 80 % | 92 % |
| src/navigation | 90 % | 90 % |
| src/pages | 89 % | 86 % |
| src/map | 23 % | 71 % |
| src/three | 38 % | 84 % |
| src (entry files) | 57 % | 0 % |

The two drawing folders are low because the tests have no canvas or WebGL: their calculations are tested, the
drawing is checked by eye.

## Size (non-blank lines; generated API types, dependencies and documents excluded)
| Language | Files | Code | Tests |
|---|---|---|---|
| Python | 150 | 10,972 | 5,781 |
| TypeScript (.ts) | 92 | 4,486 | 1,670 |
| TypeScript (.tsx) | 56 | 4,432 | 739 |
| JavaScript | 5 | 412 | 0 |
| YAML, batch, CSS, Dockerfile, Nginx, HTML | 8 | 405 | 0 |

## API
27 REST operations under `/api`, plus the WebSocket `/ws/runs/{id}`.

## Control performance (average waiting time per completed vehicle, seconds; seed 2026, 3600 s)
From `docs/analysis/optimised-baseline.md`.

| Network, demand | Untuned fixed | Best Webster plan | Adaptive + coordination | vs untuned | vs best Webster |
|---|---|---|---|---|---|
| demo_junction, rush hour | 18.6 | 7.5 | 7.6 | -59 % | +1 % |
| demo_junction, uneven | 16.5 | 5.7 | 5.5 | -67 % | -3 % |
| synchro_town, rush hour | 143.4 | 72.8 | 32.2 | -78 % | -56 % |
| synchro_town, uneven | 64.6 | 24.9 | 12.6 | -81 % | -49 % |
| murree_road, rush hour | 49.0 | 17.5 | 15.9 | -68 % | -9 % |
| murree_road, uneven | 37.5 | 16.8 | 12.8 | -66 % | -23 % |

## Demo scenarios (900 s, seed 2026, in the Docker stack)
| Scenario | Fixed timer wait | Adaptive wait |
|---|---|---|
| Demo 1: rush hour with ambulance | 77.09 s | 26.87 s |
| Demo 2: school dismissal | 46.42 s | 23.09 s |
| Demo 3: Murree Road rush hour | 39.21 s | 13.82 s |
