# Debugging log (real bugs only)

## BUG-001 — School crossing silently discarded by netconvert
- **Date / milestone:** 2026-12-02 · M1
- **Symptom:** building synchro_town failed with `J2: phase groups name unknown approaches ['P']` — the WALK phase had no pedestrian links to control.
- **How we traced it:** grepped the pass-1 `.net.xml` for `function="crossing"` (none) and saw walking areas at *every* junction; re-ran netconvert by hand and got `Warning: Invalid pedestrian topology at junction 'J2'; crossing ':J2_c0' starts and ends at walkingarea ':J2_w0'`. Our builder only failed on warnings in the second pass, so the first-pass warning was invisible.
- **Root cause:** road lanes allow pedestrians by default, so the whole of J2 became one walkable area and the crossing had the same walking area at both ends; netconvert dropped it.
- **Fix:** `sumo/build/netbuild.py` `write_plain` sets `disallow="pedestrian"` on every road edge (only School Road sidewalks are walkable); `build_network` now fails on warnings from *both* netconvert passes.
- **Regression test:** `tests/unit/test_network_spec.py::test_synchro_town_has_every_feature`, `tests/integration/test_sumo_e2e.py::test_school_crossing_pedestrians_get_the_walk_phase`

## BUG-002 — "Unsafe green phase" at J3
- **Date / milestone:** 2026-12-02 · M1
- **Symptom:** the build's load check failed: `Warning: Unsafe green phase 3 in tlLogic 'J3' … Lane 'j3s_out_0' is targeted by 2 'G'-links. (use 'g' instead)`.
- **How we traced it:** the lane named in the warning is the single-lane Mall Road exit; both lanes of the two-lane one-way street go straight into it.
- **Root cause:** the generated program gave every non-right-turn link a protected `G`, even when two green links merge into the same target lane.
- **Fix:** `netbuild._green_state` — within a phase, only the first link into a target lane keeps `G`; the others become permissive `g` (yield).
- **Regression test:** `tests/unit/test_network_spec.py::test_green_state_demotes_merging_links`, `tests/integration/test_sumo_e2e.py::test_network_loads_without_errors_or_warnings`

## BUG-003 — Route files differ between identical runs
- **Date / milestone:** 2026-12-02 · M1
- **Symptom:** two duarouter runs with the same trips and `--seed` produced files that `cmp` reported as different (`char 79, line 3`).
- **How we traced it:** `head` on both files: the header comment contains `generated on <timestamp>` and the full configuration with absolute paths.
- **Root cause:** SUMO tools always write a provenance comment; duarouter 1.28 has no option to omit it.
- **Fix:** `DemandGenerator._route` strips the leading comment block; the trip generator itself uses only seeded `random.Random` streams.
- **Regression test:** `tests/integration/test_sumo_e2e.py::test_route_files_are_byte_identical`, `tests/unit/test_demand_trips.py::test_same_inputs_give_identical_trips`

## BUG-004 — "Another vehicle type with the id 'wagon' exists"
- **Date / milestone:** 2026-12-02 · M1
- **Symptom:** SUMO refused to load a generated route file together with the network's `.sumocfg`: `Error: Another vehicle type (or distribution) with the id 'wagon' exists.`
- **How we traced it:** the routed file contained `<vType id="wagon" …>` and `<vType id="car" …>` copies although the trips file had none.
- **Root cause:** duarouter writes every vType a vehicle uses into its output; the `.sumocfg` already loads `common/vtypes.add.xml`.
- **Fix:** `DemandGenerator._route` removes `<vType …/>` lines from duarouter's output, so `vtypes.add.xml` stays the single source (the ambulance type, never used in routes, is still defined for M2).
- **Regression test:** `tests/integration/test_sumo_e2e.py::test_route_files_are_byte_identical` (asserts no `<vType`), `test_demo_junction_300_s`

## BUG-005 — Garbled decision reasons in Windows logs
- **Date / milestone:** 2026-12-02 · M1
- **Symptom:** with `-v`, decision lines read `SWITCH → WALK: queue 8 veh vs 5 on E�W`.
- **How we traced it:** only non-ASCII characters were affected (`→`, the en dash in `E–W`); Python reported `cp1252` as the encoding of the redirected stderr.
- **Root cause:** on Windows, piped/redirected stdio uses the ANSI code page; `→` cannot be encoded (logging fell back to an escape) and `–` was written as a cp1252 byte.
- **Fix:** `synchro/cli.py` `use_utf8` reconfigures stdout and stderr to UTF-8 in `configure_logging`.
- **Regression test:** `tests/unit/test_cli.py::test_use_utf8_fixes_cp1252_streams`

## BUG-006 — Adding two vehicles in one step killed the whole simulation
- **Date / milestone:** 2026-12-02 · M2 (found while adding the missing M1 tests for `add_vehicles`)
- **Symptom:** the second `add_vehicles` call in the same step ended with `Error: ... The vehicle 'through.added.0.0' to add already exists.` followed by `Connection closed by SUMO` — not just a refused insert, the run was gone.
- **How we traced it:** new sumo-marked test calling `add_vehicles` twice before `step()`; the error names the repeated id.
- **Root cause:** `SumoTraciAdapter.add_vehicles` built ids from route, simulation second and loop index, which repeats across calls in one second. SUMO treats a duplicate id from TraCI as fatal. A demand surge (M2) adds vehicles exactly this way.
- **Fix:** ids come from a per-adapter `itertools.count`.
- **Regression test:** `tests/integration/test_sumo_network_changes.py::test_add_vehicles_twice_in_the_same_step`

## BUG-007 — Blocking a road killed the whole simulation
- **Date / milestone:** 2026-12-02 · M2 (found while building a spillback experiment: close every lane of one edge mid-run)
- **Symptom:** a few steps after closing all lanes of `eb_p3_j3`, the run ended with `TraciConnectionError`; the adapter's one reconnect also failed.
- **How we traced it:** the TraCI error only said the connection closed; SUMO's own log (`--log`) held the cause: `Error: Vehicle 'veh00518' has no valid route. No connection between edge 'eb_u_p3' and edge 'eb_p3_j3'. Quitting (on error).`
- **Root cause:** SUMO checks a vehicle's route when it is inserted; a route through a fully closed edge is an error, and route errors are fatal by default. Closing a single lane never showed it. The ROAD_BLOCKAGE incident does exactly this.
- **Fix:** the adapter starts SUMO with `--ignore-route-errors true` (vehicles queue before the closure) and offers `reroute_around(edge)` for vehicles that have an alternative.
- **Regression test:** `tests/integration/test_sumo_network_changes.py::test_closing_every_lane_does_not_kill_the_run`

## BUG-008 — Pedestrians got 5 s instead of 8 s when an ambulance arrived during WALK's clearance
- **Date / milestone:** 2026-12-02 · M2 (found re-reading `_watch_emergency` before closing the milestone)
- **Symptom:** if the WALK phase was already in its yellow, heading to the very phase the ambulance needed, the emergency green came after the normal 3 + 2 s, not the 8 s pedestrian clearance that pre-emption guarantees.
- **How we traced it:** suspected from the condition in code, then confirmed with a new test that failed with `assert (30.0 - 25.0) >= 8`. The earlier pedestrian-clearance tests all raised the ambulance while WALK was still green, which takes the other code path.
- **Root cause:** `_watch_emergency` returned early when the transition's target already equalled the ambulance's phase, and so never applied the longer emergency clearance.
- **Fix:** return early only if the target matches **and** the running clearance is at least the emergency one; otherwise lengthen the all-red.
- **Regression test:** `tests/unit/test_preemption.py::test_walk_already_clearing_towards_the_ambulance_still_gets_8_s`

## BUG-009 — A live incident could be cleared almost as soon as it was applied
- **Date / milestone:** 2026-12-02 · M3 (found while re-reading the injection path during the live API tests)
- **Symptom:** none seen in a run yet; an incident injected into a fast run would end after a fraction of its duration, or in the next step.
- **How we traced it:** `IncidentService.inject` takes "now" from `simulation_runs.sim_time_sec`, which the persister writes once per wall-clock second (at 6x that is up to 6 simulated seconds old, at max speed far more). The runner expires an incident at `start_at_sec + duration_sec`. Confirmed with a test that injects a 20 s closure 30 s "late": it failed with `(32.0, 'cleared') != (51.0, 'cleared')`.
- **Root cause:** the expiry was counted from the requested start, not from the step at which the incident could first take effect.
- **Fix:** `SimulationRunner.enqueue_incident` moves a start that has already passed to the next step; `RunPersister` stores that real start on the row, so the overlap rule sees the actual time window.
- **Regression test:** `tests/unit/test_worker_bridge.py::test_a_live_incident_lasts_its_whole_duration_even_if_now_was_stale`

## BUG-010 — demo_flow.py crashed while printing a decision reason on Windows
- **Date / milestone:** 2026-12-02 · M3 (first end-to-end run of the script against a live server)
- **Symptom:** exit status 1 after the first stream: `UnicodeEncodeError: 'charmap' codec can't encode character '→'`. The runs themselves were fine.
- **How we traced it:** the traceback message named the character; U+2192 is the arrow the controllers put in decision reasons (`SWITCH → N–S`). The output was a pipe, so Python used the Windows code page cp1252, which has no arrow.
- **Root cause:** the script assumed the console could encode any text that the API returns.
- **Fix:** `stdout` and `stderr` are reconfigured with `errors="replace"`.
- **Regression test:** `tests/integration/test_live_api.py::test_demo_flow_passes_against_a_live_server` (forces `PYTHONIOENCODING=cp1252`)

## BUG-011 — The Compare page described the change the wrong way round
- **Date / milestone:** 2026-12-04 · M4 (found reading a screenshot of the first end-to-end run in a real browser)
- **Symptom:** the table showed "Fixed timer (run 2)", "Adaptive (run 3)" and -67.4 %, but the note below said "Change is the second run against the first". The first run picked was the adaptive one, so the note claimed the opposite of what was computed.
- **How we traced it:** compared the two drop-downs with the column headers in the screenshot. The page swaps the pair so that the fixed-timer run is always the base; the sentence had been written for the unswapped order. The component test checked the numbers and the headers but not the sentence.
- **Root cause:** explanatory text that referred to selection order, while the calculation used a different order.
- **Fix:** the note names the two runs ("Change is Adaptive (run 3) compared with Fixed timer (run 2)"), built from the same variables as the columns.
- **Regression test:** `frontend/src/test/pages.test.tsx` › "compares two runs with the fixed timer as the base" (picks the adaptive run first)

## BUG-012 — Navigation after saving silently did nothing in the tests
- **Date / milestone:** 2026-12-04 · M4 (writing the scenario form tests)
- **Symptom:** the scenario was posted and the success message appeared, but the router stayed on `/scenarios/new`. No assertion pointed at a cause.
- **How we traced it:** logged the request body (correct) and the `navigate` call (made), then ran the one test with all output: two unhandled rejections, `RequestInit: Expected signal ("AbortSignal {}") to be an instance of AbortSignal`.
- **Root cause:** React Router builds a `Request` for every navigation. Under Vitest that is Node's `Request`, while the `AbortController` is jsdom's, and Node rejects the foreign signal. A browser has only one `AbortSignal`, so the app itself was not affected.
- **Fix:** `frontend/src/test/setup.ts` replaces `Request` with a subclass that drops the signal.
- **Regression test:** `frontend/src/test/scenarioForm.test.tsx` › "creates a scenario with an incident" (asserts the new path)

## BUG-013 — A tree grew in the middle of a junction
- **Date / milestone:** 2026-12-05 · M5 (the placement test on the real `murree_road` geometry)
- **Symptom:** "puts nothing on a road, sidewalk or junction" failed with one tree at (3648.8, 249.4). The other two networks passed.
- **How we traced it:** checked that point against every lane and junction polygon: no lane within 8 m, but inside the `SR` junction polygon, 10 m from its nearest edge.
- **Root cause:** the obstacle grid stored only the outline of each junction. A circle or building wholly inside a large junction touched no outline and was accepted.
- **Fix:** `CapsuleGrid.addArea` keeps the filled polygon and both queries first ask whether the object is inside one.
- **Regression test:** `frontend/src/test/placement.test.ts` › "forbids the inside of a large area, far from its outline"

## BUG-014 — An incident at the edge of the network could not be seen from the overview
- **Date / milestone:** 2026-12-05 · navigation work (screenshot of the incident beacons from "Overview")
- **Symptom:** of four active incidents, the road blockage on Canal Street had no ring or label in the picture, and the label of the speed restriction was cut off at the right edge.
- **How we traced it:** counted the beacons in the screenshot against the incident list, then compared the missing road's coordinates (y from 0) with what the overview pose framed.
- **Root cause:** the overview camera was computed from the signalised junctions only, so roads that run beyond the outermost signals lay outside the picture.
- **Fix:** `overviewPose` frames the network's bounds, with room for the nearer southern edge.
- **Regression test:** `frontend/src/test/camera.test.ts` › "shows the whole of <network> from the overview" (projects every corner into the camera)

## BUG-015 — "Back" was offered after a quality change, with nowhere real to go
- **Date / milestone:** 2026-12-05 · navigation work (browser check on `murree_road`)
- **Symptom:** after one jump and then switching Quality to Low, "Back to previous view" stayed enabled; it would have moved to a view the user had not just left.
- **How we traced it:** the check printed `after quality change, back disabled: false`. The quality change rebuilds the canvas, which sees the last camera request again.
- **Root cause:** the camera rig recognised a repeated request by "first one seen and number above 1", so the very first request of a view (number 1) was treated as new and remembered.
- **Fix:** the rig records the request number present when its canvas is created; that request is a replay (`isReplay`).
- **Regression test:** `frontend/src/test/navigationCamera.test.tsx` › "knows a request that a rebuilt canvas found already there"

## BUG-016 — Every simulation failed in the Docker stack although login and geometry worked
- **Date / milestone:** 2026-12-07 · M6 (first `demo_flow.py` through the containers)
- **Symptom:** all runs ended FAILED: `SUMO_HOME does not exist: /app/backend/C:\Program Files (x86)\SUMO\`. All containers reported healthy.
- **How we traced it:** the run's error message showed a Windows path inside the Linux container; that value only exists in `backend/.env`.
- **Root cause:** the image sets `SUMO_HOME`, but Compose's `env_file` has priority over an image's `ENV`, so the developer's local setting replaced it.
- **Fix:** `docker-compose.yml` sets `SUMO_HOME` under `environment:`, which has priority over `env_file`.
- **Regression test:** none automated; the check is `scripts/demo_flow.py` against the stack (user manual, "Running with Docker").

## BUG-017 — A test passed on Windows and failed on Linux
- **Date / milestone:** 2026-12-07 · M6 (running the backend tests in a Linux container, as CI would)
- **Symptom:** `test_demo_flow_passes_against_a_live_server` failed with `UnicodeDecodeError: 'utf-8' codec can't decode byte 0x96`.
- **How we traced it:** ran the single test in the container; byte 0x96 is the en dash in cp1252.
- **Root cause:** the test told the child process to write cp1252 but read its output with the platform's default encoding: cp1252 on Windows, UTF-8 on Linux.
- **Fix:** the test reads with `encoding="cp1252"`.
- **Regression test:** the same test, run on both platforms.

## BUG-018 — Every database command on the host suddenly took over two minutes
- **Date / milestone:** 2026-12-07 · M6 (testing `start-demo.cmd`)
- **Symptom:** the script took 4.5 minutes, and once gave up waiting for the API. Nothing failed outright.
- **How we traced it:** timed each step: Docker 1.5 s, `alembic upgrade head` 134 s, `seed` 135 s, a bare import 3.8 s. So the time was in connecting.
- **Root cause:** the new compose file published PostgreSQL on `127.0.0.1` only. `DATABASE_URL` says `localhost`, which is tried as `::1` first; that attempt hung until it timed out before IPv4 was used.
- **Fix:** publish the port on both `127.0.0.1` and `::1` (still loopback only). `alembic upgrade head` takes 3 s again.
- **Regression test:** none automated; `start-demo.cmd` is timed in the manual check.

## BUG-019 · A locked boolean accepted the number 1
- **Symptom:** `test_invalid_scenarios_are_422` failed: `{"coordination_enabled": 1}` was accepted.
- **How traced:** the case had passed while the field was `StrictBool`; the only change was to `Literal[True]`.
- **Root cause:** `Literal[True]` matches by equality, and `1 == True` in Python, so strictness was lost.
- **Fix:** `Annotated[StrictBool, AfterValidator(...)]` (`LockedOn` in `api/schemas.py`).
- **Test:** the `1` and `False` cases of `test_invalid_scenarios_are_422`.

## BUG-020 · The first second of rain teleported dozens of vehicles
- **Symptom:** a disrupted run logged "Teleporting vehicle ...; collision" for many vehicles at the second the rain started.
- **How traced:** every warning carried the same time stamp as the "incident applied: rain" line, with gaps of about -1.25 m.
- **Root cause:** rain multiplied the vehicle types' `minGap`; vehicles already queued at the old gap were suddenly closer than allowed, which SUMO treats as a collision.
- **Fix:** rain changes top speed and `tau` (time headway) only (`SumoTraciAdapter.set_rain`).
- **Test:** `test_sumo_disruption.py`; the comparison run is also checked for collision warnings.

## BUG-021 · A breakdown ended the whole run
- **Symptom:** `stop for vehicle 'stalled_...' on lane 'wb_j2_p1_0' is not downstream the current route`, then a traceback.
- **How traced:** the same call worked on another edge; the difference was a position with more than two decimals.
- **Root cause:** the vehicle was inserted at the position rounded to 2 decimals but told to stop at the unrounded one, which could lie just behind it.
- **Fix:** round once and use that value for both (`add_stopped_vehicle`).
- **Test:** `test_a_broken_down_vehicle_stands_then_disappears` uses an awkward fraction.

## BUG-022 · A surge during a blockage ended the run
- **Symptom:** `compare --all --auto-incidents` stopped on murree_road: `Vehicle 'surge_...' ... is not allowed to depart on any lane of edge 'eb0'`.
- **How traced:** the log showed a road blockage applied on `eb0` one step before, while a demand surge was still inserting vehicles whose routes start there.
- **Root cause:** incidents can now overlap; `add_vehicles` let SUMO's refusal escape as a fatal error.
- **Fix:** a refused vehicle is logged and skipped; an ambulance that cannot enter is rejected like any other impossible incident.
- **Test:** `test_a_vehicle_for_a_closed_road_is_skipped_not_fatal`.

## BUG-023 · Login page cars drove through each other
- **Symptom:** the decorative cars behind the login card overlapped at the junction and where the road widens.
- **How traced:** a test that moves the traffic for ten minutes and measures the gap between every pair of car bodies; a printout of the closest pairs.
- **Root cause:** cars entered a junction while crossing traffic was still inside, and paths chained from lane to lane jogged sideways at widenings.
- **Fix:** a car crosses only when the junction is clear and there is room beyond it; each path is one straight line (`three/loginTraffic.ts`).
- **Test:** `loginTraffic.test.ts`.

## BUG-024 · "Invalid type 'breakdown' for vehicle" ended runs
- **Symptom:** a run on synchro_town failed when a breakdown or accident started.
- **How traced:** `vtypes.add.xml` had no `breakdown` or `wreck` entry, though both had been added to it.
- **Root cause:** the file is generated by `build_networks.py`; the two types had been typed into the output, and the next rebuild overwrote them. The tests that would have noticed were not rerun after that rebuild.
- **Fix:** the types are in the generator's `VTYPES`; an incident whose type is missing, or that SUMO refuses, is rejected and recorded in the run's events instead of ending the run.
- **Test:** `test_incident_vehicle_types.py` (including: the committed file equals what the generator writes).

## BUG-025 · SUMO errors when rerouting around a blockage past an office or school stop
- **Symptom:** `could not assign stop 'busStop:place_school_main' after rerouting`; a full-run test failed on the error in SUMO's log.
- **Root cause:** `reroute_around` also rerouted cars with a drop-off stop, whose new route could not reach it.
- **Fix:** those cars keep their route and wait. **Test:** `test_scheduled_incidents_in_a_full_run`.

## BUG-026 · Vehicles vanished at schools and offices; "parked" cars sat in the lane
- **Symptom:** cars disappeared mid-road in front of a place; after adding car parks, a live-position test found many cars across the lane.
- **Root cause:** trips ended at the place (`arrivalPos`); then SUMO's roadside parking put cars on the lane centre of this left-hand network.
- **Fix:** trips park and continue to an exit; each car park lists explicit spaces beside the kerb (`netbuild._parking_spaces`).
- **Test:** `test_sumo_parking.py`, `test_live_vehicle_positions_lie_on_the_geometry`.

## BUG-027 · The ambulance tried to stop in a pavement lane (run 53)
- **Symptom:** the run failed with "Unexpected TraCIException"; SUMO log: `Vehicle 'ambulance_...' is not allowed to stop on lane 'j2s_out_0'`.
- **How traced:** the failed run's `sumo.log` in `sumo/runs/api/run53/log`; `j2s_out` has a pavement as lane 0.
- **Root cause:** `stop_beside` always used lane index 0, and nothing caught a refused command.
- **Fix:** the stop uses the kerb-most lane a car may use; a refused command is a `SimulatorCommandError`.
- **Test:** `test_an_accident_on_a_school_road_gets_its_ambulance` (real SUMO, no `Error` line in the log).

## BUG-028 · "The subscription to remove was not found" (run 41)
- **Symptom:** eight SUMO error lines; the run was not harmed.
- **Root cause:** removing a marker or wreck that never departed tried to unsubscribe a vehicle that was not subscribed.
- **Fix:** the adapter remembers which vehicles it subscribed. **Test:** `test_breakdown_and_works_start_and_end_without_a_sumo_error`.

## BUG-029 · One refused SUMO command ended the whole run (runs 34 and 53)
- **Symptom:** `FAILED: Unexpected TraCIException`, from an incident.
- **Root cause:** `_guarded` only wrapped a lost connection; any other TraCI exception left the adapter unchanged and escaped to the worker.
- **Fix:** `SimulatorCommandError`; the incident manager catches it per incident, drops that incident (or the ambulance response), logs it and records `INCIDENT_FAILED` in the run's events; the run goes on.
- **Test:** `test_a_refused_command_drops_the_response_and_the_run_goes_on`.

## BUG-030 · Ambulance routes could turn round, and planning printed dozens of "No connection" warnings
- **Symptom:** SUMO warnings `No connection between edge 'x' and edge 'y' found` in every incident run; a route could use the U-turn slot.
- **Root cause:** reachability was asked of SUMO (`findRoute`) for every entrance and exit; and nothing looked at the direction of consecutive edges.
- **Fix:** routes are planned on the map data (`network_facts`), and a route whose direction reverses (dot product below -0.5 between consecutive edges) is refused.
- **Test:** `test_the_ambulance_never_turns_round_and_stops_on_a_car_lane`.

## BUG-031 · An accident on a one-way entrance logged an error; live crashes overlapped by 10 cm
- **Symptom:** `no ambulance can reach j3n_in without turning round` (ERROR); SUMO `collision ... gap=-0.10` at every live crash.
- **Root cause:** entrances without a matching exit were not depots; `crash` closed the gap to -0.1 m.
- **Fix:** every entrance is a depot (the exit is then the nearest open one); the gap is 0.4 m. **Test:** the matrix run (20 runs, no error) and `test_a_watched_run_has_live_accidents_that_are_towed_and_counted`.

## BUG-032 · An ambulance waiting behind a queue never "arrived"
- **Symptom:** on a one-lane school road the ambulance stopped 8 m short of its stop, so the accident never cleared early.
- **Root cause:** cars queued at the wreck stood on the stop position; arrival meant "stopped at the stop".
- **Fix:** standing on the accident's road within 40 m of the stop counts as arrived. It still never drives through other vehicles.
- **Test:** `test_an_ambulance_waiting_in_the_queue_near_its_stop_has_arrived` (fails when the queue clause is removed, passes with it).

## BUG-033 · Cars waited inside junctions and hit crossing traffic (1 junction collision in a rush-hour run at 08:00)
- **Symptom:** at 08:00 SUMO logged a junction collision (`:J1_9_0`, `:U_4_0`) and drawn cars overlapped in junctions.
- **How traced:** counted SUMO "collision" lines over 24 runs (4 presets, 6 seeds); the vehicles were give-way turns (right turns, U-turns) waiting at an *internal waiting point inside the junction*, on the path of crossing traffic.
- **Root cause:** SUMO's default `contPos` lets a turning car stop inside the junction. Fix: every connection is written with `contPos="0"` (`wait_at_stop_line`), so a give-way car waits at the stop line.
- **Test:** `test_sumo_no_collisions.py` (six real 900 s runs at 08:00: no collision) and `test_every_movement_waits_at_the_stop_line_not_inside_the_junction`. Both fail on the old network and pass on the new one (proof run: old 1, 1, 2 collisions in three cases; new 0 in all six).

## BUG-034 · A free left turn drove over the school crossing while pedestrians walked (2 vehicle-person collisions)
- **Symptom:** `SCHOOL_DISMISSAL`, seed 13: two collisions between a car and a pedestrian at `:J2_0_0`.
- **Root cause:** the left turn into `j2s_out` was a free left (always green) but crosses the pedestrian crossing, which has its own WALK phase.
- **Fix:** `signal_program` leaves a movement out of the free-left set when its source or target edge is crossed.
- **Test:** `test_a_left_turn_over_the_school_crossing_stops_while_pedestrians_walk` (WALK phase state is red for those links) and the six no-collision runs.

## Test-environment noise (not product bugs)
- A frontend test called `/runs/12/incidents` with no mock (MSW warning): a default handler was added.
- jsdom printed "Not implemented: HTMLCanvasElement.getContext" for every WebGL check: `getContext` is stubbed to return null in the test setup.
- React Router's "Future Flag" notice: the app and the tests now opt in to the v7 behaviour.
- Under a full parallel run, the lazily loaded 3D view needed more than 1 s to appear in four tests: the wait is now 6 s; nothing was skipped.
