# Screenshots for the report

Start the database, API and `npm run dev` (HANDOFF.md). Use a 1440 px wide window or wider.
Save as `docs/screenshots/NN-name.png`.

| # | Screenshot | How to reach it |
|---|---|---|
| 01 | Login | open `/login` signed out |
| 02 | Wrong password message | sign in as `analyst` with a wrong password |
| 03 | Dashboard | sign in as `analyst`, after at least one completed run |
| 04 | Scenario list | Scenarios |
| 05 | New scenario, filled in | Scenarios, New scenario, choose synchro_town |
| 06 | Vehicle mix not 100 % (Save disabled) | move the car slider |
| 07 | Field errors | set Duration to 30 and press Save scenario |
| 08 | Incident schedule editor | Add incident twice: a lane closure and an ambulance |
| 09 | Run launcher with network metadata | Start a run |
| 10 | "Too many runs at once" | start 4 runs at 1x, then a fifth |
| 11 | Live Monitor, adaptive, rush hour | start on synchro_town at 3x, wait about 2 minutes of sim time |
| 12 | Close-up: left-hand traffic and signal heads | scroll to zoom on one junction |
| 13 | Ambulance highlighted | inject Ambulance on a main-road edge, follow the white vehicle with the ring |
| 14 | Lane closure marked on the map | inject a lane closure on `eb_j2_u` |
| 15 | Decision feed and metric charts | scroll down the Live Monitor |
| 16 | Reconnecting banner | stop uvicorn (Ctrl+C) while watching a run |
| 17 | Interrupted run after restart | start uvicorn again and wait for the banner "Run failed" |
| 18 | Run history with Completed and Stopped | Run history, after stopping one run |
| 19 | Results of a completed run | Run history, open a completed run |
| 20 | Results of a stopped run | open a stopped run |
| 21 | Compare adaptive with fixed | finish one run of each mode of one scenario, then Compare |
| 22 | VIEWER: no controls | sign in as `viewer`, open Scenarios and a live run |
| 23 | 403 page | as `viewer`, type `/runs/new` in the address bar |
| 24 | 404 page | open `/nowhere` |

## 3D view

`npm run shots` saves 01–07 of `docs/screenshots/3d/` by itself (see `frontend/README.md`). Retake them by
hand if you prefer a different angle. On a run of `synchro_town` press **3D**:

| # | Screenshot | How to reach it |
|---|---|---|
| 25 | Overview in rush hour | Camera: Overview, after about 5 simulated minutes |
| 26 | Street level | Camera: Street level (left-hand traffic is easy to see) |
| 27 | Junction close-up with signal heads | Camera: Junction close-up; press again for School Chowk |
| 28 | Lane closure with cones | inject a lane closure on `eb_p2_j2` lane 1, close-up of School Chowk |
| 29 | Following the ambulance | inject Ambulance on `eb_p3_j3`, then Follow ambulance |
| 30 | Pre-empted junction (ring and beam) | pause when the red notice appears, close-up of the junction it names |
| 31 | Pedestrians waiting and crossing | run a School dismissal scenario, close-up of School Chowk |
| 32 | School and school-zone markings | Overview, then zoom on the school south of School Chowk |
| 33 | `murree_road` street level | run `murree_road`, Camera: Street level |
| 34 | Quality Low | set Quality to Low |
| 35 | WebGL fallback message | start Edge with `--disable-webgl`, press 3D |

## Navigation and incident location

| # | Screenshot | How to reach it |
|---|---|---|
| 36 | Places menu open | run `synchro_town`, press Places |
| 37 | A place in 3D | Places: School zone (or U-turn slot) |
| 38 | A place in 2D with its highlight | switch to 2D, Places: School Chowk, capture within 2 seconds |
| 39 | Beacons from the overview | inject two or three incidents, Places: Whole network |
| 40 | Located incident in 3D | press Locate on a lane closure |
| 41 | Located incident in 2D | switch to 2D, press Locate |
| 42 | Back to previous view available | after any jump, show the toolbar |

## December 2026 features

Run `synchro_town` at 3x unless it says otherwise. Save as `docs/screenshots/NN-name.png`.

| # | Screenshot | How to reach it |
|---|---|---|
| 43 | Login page with the 3D backdrop | open `/login` signed out (taken: `docs/screenshots/login.png`) |
| 44 | Login page at night | open `/login` after sunset, or `login-night.png` |
| 45 | Scenario form with the preset picker | Scenarios, New scenario, open Preset |
| 46 | Run page: scenario line, weather, mode | start any run; the lines above the map |
| 47 | 3D view with the clock pill | open 3D, look bottom left |
| 48 | Full-screen button, both icons | 3D, press Full screen (inward icon), then Esc |
| 49 | Night with lamps, windows, headlights | scenario starting 21:00 (taken: `3d/night-new-*.png`) |
| 50 | Rain over a patch of road | weather Rain, or a Random scenario (taken: `3d/weather-rain.png`) |
| 51 | Smog | scenario 08:00, weather Smog (taken: `3d/weather-smog.png`) |
| 52 | Road works with cones and barrier | inject Road works on `wb_e_j3` (taken: `3d/road-works.png`) |
| 53 | Demand surge tint and the short message | inject a Demand surge, capture within 5 seconds |
| 54 | Offices and schools | Places, whole network (taken: `3d/places-overview.png`) |
| 55 | Cars parked and turning in at a school | start 06:55, click a school |
| 56 | Click a school: camera moved there | click a school or office, then click it again |
| 57 | Accident with an ambulance beside it | inject an Accident, wait 90 s simulated |
| 58 | Compare page: three feature sections | Compare |
| 59 | Results page: incidents before, during, after | open Results of a run with incidents |
