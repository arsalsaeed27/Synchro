# Representative test cases

Executed on 2026-12-07 on Windows 11 (backend suite 524 passed, frontend suite 268 passed). "Actual" is what
that run or the named manual run produced. Feature numbers: **F1** scenario and network configuration,
**F2** adaptive signal control, **F3** incidents and emergencies, **F4** live monitoring, **F5** results,
comparison and access. Check these numbers against the feature list in the Phase 2 report before pasting.

| ID | F | Input | Expected | Actual | Result | Source |
|---|---|---|---|---|---|---|
| TC01 | F2 | controller asks to switch after 9, 9.99, 10, 11 s of green | held below 10 s, switched from 10 s | HOLD, HOLD, SWITCH, SWITCH | Pass | `test_safety_guard.py::test_switch_needs_min_green` |
| TC02 | F2 | extension requested at 55, 58.5, 59, 60 s of green | green never exceeds 60 s | +5 s, +1 s, +1 s, forced SWITCH | Pass | `::test_extend_is_capped_at_max_green` |
| TC03 | F2 | green already 60, 61, 90 s | forced switch to the next phase | SWITCH in all three | Pass | `::test_max_green_forces_switch_to_next_phase` |
| TC04 | F2 | any switch | 3 s yellow and 2 s all-red first | padded as expected | Pass | `::test_switch_is_padded_with_yellow_and_all_red` |
| TC05 | F2 | real SUMO, `synchro_town`, school dismissal, 1800 s, seeds 5 and 2026 | no pedestrian waits more than 65 s (60 s limit plus 5 s clearance) | longest 63 s and 64 s | Pass | `test_sumo_e2e.py::test_real_pedestrians_never_wait_past_the_limit` |
| TC06 | F3 | each of the five incident types applied, then expired | network exactly as before | every lane restored for all five | Pass | `test_incident_manager.py::test_every_type_applies_and_restores_exactly` |
| TC07 | F3 | the same against real SUMO | lane permissions and speeds restored | restored for all five | Pass | `test_sumo_incidents.py::test_apply_then_restore_is_exact` |
| TC08 | F3 | ambulance through `synchro_town`, adaptive against fixed timer | less waiting and travel time; yellow and all-red never skipped; no collisions | adaptive: waited 0 s, 107 s travel; fixed: waited 126 s, 270 s travel; no collisions | Pass | `test_sumo_preemption.py::test_ambulance_gets_safe_green_waves` |
| TC09 | F3 | ambulance arrives while the walk phase is already clearing | pedestrians still get 8 s clearance | 8 s given | Pass | `test_preemption.py::test_walk_already_clearing_towards_the_ambulance_still_gets_8_s` |
| TC10 | F3 | 20 s closure injected when the API's idea of "now" is 30 s old | applied at once and lasts 20 s | applied at 31 s, cleared at 51 s | Pass | `test_worker_bridge.py::test_a_live_incident_lasts_its_whole_duration_even_if_now_was_stale` |
| TC11 | F5 | every protected route called as admin, analyst, viewer and signed out | 401 without token, 403 for the wrong role, allowed otherwise | as expected for every route | Pass | `test_api.py::test_role_matrix` |
| TC12 | F5 | wrong password, unknown user, repeated failures | same 401 message; then 429 | as expected | Pass | `test_api.py::test_login_does_not_reveal_whether_the_user_exists`, `::test_login_is_throttled` |
| TC13 | F1 | same scenario and seed generated twice | identical route files | byte for byte identical | Pass | `test_sumo_e2e.py::test_route_files_are_byte_identical` |
| TC14 | F1 | 300 s rush hour, seed 2026, run on Windows and again in the Linux containers | same results | fixed 33.65 s, adaptive 17.27 s average wait in both | Pass | manual: `scripts/demo_flow.py` |
| TC15 | F4 | WebSocket messages that are not JSON, have wrong types or an unknown type | ignored, app keeps running | refused with a reason, no crash | Pass | `frontend/src/test/parse.test.ts`, `runSocket.test.ts` |
| TC16 | F5 | compare 25 with 50; 0 with 0; 3 with 0; lower wait and higher throughput | -50 %, 0 %, not defined; both marked better | as expected | Pass | `frontend/src/test/compare.test.ts` |
| TC17 | F4 | Places list for the three networks | only features each network has | town: 13 entries; Murree: 8; demo junction: 2 | Pass | `frontend/src/test/places.test.ts` |
| TC18 | F4 | locate each incident type, a missing road, an ambulance not yet on the road | a position, or none and Locate disabled | as expected | Pass | `frontend/src/test/incidentLocation.test.ts`, `navigationUi.test.tsx` |
| TC19 | F1 | `seed --demo` run twice | three demo scenarios, once | 3 created, then 0 | Pass | `test_database.py::test_demo_seed_adds_three_scenarios_once` |
| TC20 | F4 | `docker compose up --build` from a clean copy; sign in and run through Nginx | app on port 8080, stream arrives, results saved | all demo scenarios completed in both modes; stream and results correct | Pass after BUG-016 fix | manual, user manual section 3 |
