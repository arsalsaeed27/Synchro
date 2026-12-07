# Software Construction concepts in SYNCHRO

One example per lecture topic. The full table, with Java equivalents, is `docs/sc-concepts.md`.

| Lecture topic | Example | Where |
|---|---|---|
| Type system 1: conversion and compatibility | green time narrows from float seconds to int with explicit rounding and clamping; `NewType` ids cannot be mixed up | `backend/synchro/control/safety_guard.py` (`to_whole_seconds`), `backend/synchro/ids.py` |
| Type system 2: variables, casting, upcasting and downcasting | both controllers are held as `SignalController`; reading adaptive-only scores needs a checked `isinstance` downcast that raises for the wrong class | `backend/synchro/runtime/simulation_runner.py`, `backend/synchro/runtime/debug.py` |
| Static vs dynamic binding | `controller.decide()` is chosen at run time (Strategy); `SafetyGuard.to_whole_seconds` is a static method fixed where it is written | `backend/synchro/control/` |
| Abstract classes and interfaces | `SignalController` and `BaseRepository[T]` are abstract; `TrafficSimulator` is a structural interface that the test fake satisfies without inheriting; `VehicleModel` on the 3D side | `backend/synchro/control/signal_controller.py`, `sim/traffic_simulator.py`, `frontend/src/three/vehicles/registry.ts` |
| Exception handling | one custom hierarchy mapped to HTTP status codes; a context manager closes SUMO on any error | `backend/synchro/errors.py`, `api/error_handlers.py`, `sim/session.py` |
| Debugging | structured logs carrying the run id, a stored decision log with reasons, and real case studies (for example BUG-007 and BUG-016) | `backend/synchro/logging_context.py`, `docs/debugging-log.md` |
| Mutability and immutability | frozen value objects and DTOs against mutable database entities; readonly scene data against a per-frame matrix buffer | `backend/synchro/domain/value_objects.py`, `frontend/src/three/vehicles/fleet.ts` |
| Recursion vs iteration | the same downstream search written both ways; a property test proves they agree, and a long chain shows the recursion limit | `backend/synchro/control/network_graph.py` |
| Testing | boundary values (9/10/11 s, 59/60/61 s), equivalence classes, property-based tests, fakes, integration tests with real SUMO and a real server | `backend/tests/`, `frontend/src/test/` |
