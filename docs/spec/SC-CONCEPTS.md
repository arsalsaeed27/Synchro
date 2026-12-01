# Software Construction concepts — required in the code

The course teaches these in Java; SYNCHRO is Python + TypeScript (approved). Each concept must appear on purpose,
in real code that the project needs, with a short `# SC:` comment. Keep `docs/sc-concepts.md` (concept → file →
class/function → one-line explanation → Java equivalent) up to date. The Phase 3 report section is built from it.

| Lecture | Required evidence | Where |
|---|---|---|
| **Type System 1 — primitive vs reference types** | Immutable scalars vs shared mutable objects; detector dicts passed into the controller are copied (defensive copy) | `sim/sumo_traci_adapter.py` → `JunctionState` construction |
| **Type System 1 — type compatibility** | Subtype compatibility (AdaptiveController where SignalController expected); structural compatibility (FakeSimulator satisfies the `TrafficSimulator` Protocol with no inheritance); `NewType` ids (`RunId`, `JunctionId`) rejected by mypy when mixed | `control/`, `tests/fakes/`, `ids.py` |
| **Type System 1 — widening conversion** | int vehicle counts widen to float in phase scoring | `AdaptiveController._score_phases` |
| **Type System 1 — narrowing conversion** | float seconds → int green time: explicit `round` + clamp, with comment comparing to Java `(int)` cast | `SafetyGuard`, `PhaseCommand` creation |
| **Type System 1 — casting / promotion rules** | int+float promotion in metrics maths; guard `bool` (subtype of int) in validators; Pydantic **strict** models for scenario inputs so `"10"` is rejected (no implicit conversion) | `services/scenario_service.py`, `api/schemas.py` |
| **Type System 1 — code review / walkthrough / inspection** | PR template + review checklist used on every PR; walkthrough minutes; formal inspection of SafetyGuard + AdaptiveController with defect log | `.github/pull_request_template.md`, `docs/process/` |
| **Type System 2 — types of variables** | local, instance, class (`ClassVar`), module constant (`Final`), parameter — each labelled once in `AdaptiveController`/`SafetyGuard`/`SimulationManager` | `control/`, `runtime/` |
| **Type System 2 — type casting returns** | `ControllerFactory.create` returns the base type; `BaseRepository[T].get` returns `T` (generics carry the exact type, no casts) | `control/controller_factory.py`, `repositories/base.py` |
| **Type System 2 — upcasting (widening reference)** | `list[SignalController]` holding both controllers; `list[RunEventListener]` holding collector + broadcaster | `runtime/simulation_runner.py` |
| **Type System 2 — downcasting (narrowing reference)** | debug endpoint/panel reads `AdaptiveController.last_scores` via a checked downcast (`isinstance`); wrong type raises `TypeError` (Java `ClassCastException`); test proves it; doc note on avoiding unchecked `typing.cast` | `runtime/`, `tests/unit/test_downcast.py` |
| **Static vs dynamic binding** | dynamic: `controller.decide()` resolved at run time (Strategy); static/early: `@staticmethod` in SafetyGuard, `@classmethod` factory helpers, `functools.singledispatch` for incident types | `control/` |
| **Abstract functions & interfaces** | ABCs with `@abstractmethod` (`SignalController`, `RunEventListener`, `BaseRepository`); `Protocol` (`TrafficSimulator`); test that instantiating an ABC / incomplete subclass raises `TypeError` | `control/`, `runtime/`, `repositories/` |
| **Exception handling** | custom hierarchy + HTTP mapping; `raise … from e`; context manager `SumoSession` closes SUMO on any error; one retry on `TraciConnectionError` then FAILED | `errors.py`, `api/error_handlers.py`, `sim/` |
| **Debugging** | structured logging with run id; PhaseDecisionLog audit trail; `--gui` mode; VS Code `launch.json` (API, CLI, pytest); real entries in `docs/debugging-log.md` | `.vscode/`, `docs/` |
| **Mutability & immutability** | frozen dataclasses for value objects (assignment raises `FrozenInstanceError`, tested); `MappingProxyType`/tuples inside; only entities mutate (run status); safe to send across processes | `domain/value_objects.py` |
| **Recursion & iteration** | recursive `downstream()` with depth guard + iterative BFS version, equality property test; iteration in the simulation and decision loops | `control/network_graph.py` |
| **Testing** | unit (fake simulator), parametrised, boundary values (9/10/11, 59/60/61 s), equivalence classes for scenario inputs, Hypothesis properties, API integration, Vitest, coverage ≥ 80 % on core, CI | `tests/`, `frontend/src/**/*.test.tsx`, `.github/workflows/ci.yml` |
