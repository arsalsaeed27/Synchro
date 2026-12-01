# Software Construction concepts in SYNCHRO (kept up to date while building)

| Lecture / concept | File | Class / function | What it shows (one line) | Java equivalent |
|---|---|---|---|---|
| Type System 1 — type compatibility | backend/synchro/ids.py | `RunId`, `ScenarioId`, … (`NewType`) | ids are plain ints at run time, but mypy rejects passing one id type where another is expected | wrapper class per id (e.g. `final class RunId { private final int value; }`) |
| Type System 1 — casting / promotion rules | backend/synchro/domain/value_objects.py | `TimingLimits.__post_init__` | rejects `bool` (a subclass of `int` in Python) and non-int values instead of silently converting them | Java has no bool→int conversion; the check mirrors that strictness |
| Mutability & immutability | backend/synchro/domain/value_objects.py | `TimingLimits` (frozen dataclass) | assigning a field raises `FrozenInstanceError` (tested in `tests/unit/test_value_objects.py::test_is_frozen`) | `record TimingLimits(...)` / final fields, no setters |
| Exception handling | backend/synchro/errors.py | `SynchroError` hierarchy | one custom root, categories map to HTTP status codes; `to_body()` gives the shared error JSON | `class SynchroError extends Exception` with subclasses |
