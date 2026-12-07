# Changes since the Phase 2 design

The full record, with one row per change and its reason, is `docs/design-changes.md`. Grouped:

| Area | What changed | Why |
|---|---|---|
| Domain model and control classes | frozen value objects beside the entities; richer `JunctionState`, `PhaseCommand`, `TrafficSimulator`; `CoordinatedController` as a subclass | the safety guard, the runner and the tests need to see what is being decided; simulation works without a database |
| Safety rules | pedestrian maximum wait of 60 s; ambulance pre-emption keeps yellow and all-red and gives pedestrians 8 s clearance | found necessary while testing real pedestrian and emergency behaviour |
| Incidents | a fifth type (speed restriction); incidents are value objects that apply and restore exactly; overlapping changes to one lane are refused | each incident must be reversible and safe to combine |
| Coordination | spillback guard per approach; green wave counts a detected platoon | a phase serves two directions; penalising the whole phase was wrong |
| Networks and demand | Murree Road built synthetically; side-road pockets and demand tuning on the town network; demand generated in Python with a seed | the map import was unusable; reproducible runs |
| Simulation processes | one spawned process per run with typed messages; listeners persist and stream | the API must not load SUMO's library and must stay responsive |
| REST API | extra endpoints (pause/speed, scenario edit, run records), pagination, more 409 and 429 cases; a stopped run is FAILED "Stopped by user" | the user interface needs them; no new enum values |
| Database | extra columns for progress, audit and results | needed by history and results pages |
| Web application | `fetch` client instead of Axios; compare page works on two chosen runs; admin pages not built; extra launcher and history pages | scope of the frontend milestones and what the API offers |
| 3D view and navigation | second view beside 2D (not a full-screen replacement), generated city, pedestrians from counts, quality toggle instead of automatic scaling, Places menu and incident locate | the stream carries no pedestrian positions or buildings; usability |
| Deployment | `db.env` holds the database credentials; no TLS; networks are part of the api image, volumes hold generated routes and imports; CI builds no images and deploys nowhere | scope: a local, reproducible stack for the demonstration |
