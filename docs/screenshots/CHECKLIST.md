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
