# Code review checklist (used on every PR)

**Correctness** — Does it meet the milestone's acceptance criteria? Edge cases (empty network, no vehicles, run ends mid-incident)?
**Design contract** — Class/method/endpoint/enum names match docs/spec? Layering respected (router → service → repository; only SumoTraciAdapter imports traci)?
**Types** — Full hints; mypy strict clean; no `Any`/`# type: ignore` without a reason; NewType ids not mixed; narrowing conversions explicit.
**Immutability** — Value objects frozen; no shared mutable state across processes; defensive copies where data crosses boundaries.
**Errors** — Specific SynchroError subclasses; `raise … from e`; no bare/silent excepts; resources closed (SumoSession, DB sessions).
**Tests** — New behaviour tested; boundary values; failure paths; deterministic (seeded).
**Readability** — Clear names; small functions; docstrings on public API; `# SC:` comments where a concept is shown; no dead code or prints.
**Security** — Every route has RoleChecker (except login); no secrets committed; inputs validated with strict models.
**Performance** — No per-vehicle DB writes; snapshot throttling respected; frontend uses instancing for vehicles.

Record findings as PR comments; severity: major (must fix) / minor (should fix) / note.
