# Demo script (about 8 minutes)

## Before the audience arrives (10 minutes earlier)
1. Docker Desktop running and **not paused**; laptop plugged in.
2. `scripts\start-demo.cmd`, sign in as `analyst`.
3. Make the results for step 7: Start a run, network `synchro_town`, scenario **Demo 1**, mode **Fixed timer**,
   speed **As fast as possible**; wait for it to finish; repeat with **Adaptive**.
4. Open the 3D view once (it loads its graphics code), then go to the Dashboard.
5. Have the recorded video open in another window (record one run of this script beforehand and save it as
   `docs/screenshots/demo.mp4`; it does not exist yet).

## The demo

| Time | Click | Say |
|---|---|---|
| 0:00 | Login page, sign in as analyst | "Signals on many Rawalpindi roads run fixed timers or are switched off. SYNCHRO tests adaptive control safely in simulation. Three roles: admin, analyst, viewer." |
| 0:40 | Scenarios | "A scenario is a network, a demand level, a seed and scheduled incidents. The same seed gives the same traffic, so comparisons are fair." |
| 1:10 | Start a run: `synchro_town`, **Demo 1**, Adaptive, 3x | "An ambulance is scheduled at two minutes." |
| 1:30 | Live Monitor, 2D: signals panel and decision log | "Every decision has its reason written down. Left-hand traffic, as in Pakistan." |
| 2:10 | 3D; Places, School Chowk; then Places, School zone | "The same live data in 3D. Motorcycles, rickshaws, wagons; a pedestrian crossing with its own walk phase." |
| 3:00 | When the ambulance appears (about 2:00 simulation time) the camera follows it; point at the red notice and ring | "The controller turns signals green ahead of it, but yellow and all-red are never skipped, and pedestrians get time to clear." |
| 4:00 | Places, Whole network; Inject: Lane closure, road `Main Boulevard (eb_p2_j2)`, lane 1, 120 s | "Something goes wrong on the road. The camera goes to it; the controller sees the queue and the lost capacity." |
| 4:50 | Back to previous view; click the incident, Locate; then Clear | "Any incident can be found again. Clearing restores the road exactly." |
| 5:20 | Stop run | "A stopped run is kept, marked Stopped." |
| 5:30 | Compare: pick the finished Adaptive run of Demo 1 | "Same scenario, same seed. In our rehearsal: average wait 77 s with the fixed timer, 27 s adaptive." |
| 6:30 | Results of the adaptive run | "Queues over time per junction, and the full decision log." |
| 7:00 | Slide or `docs/analysis/optimised-baseline.md` | "To be fair: against a well-optimised fixed plan the advantage is smaller, clearly better in three of six cases. The big number is against untuned timers." |
| 7:40 | Close | "Next steps would be real counts and a real map of Murree Road. Questions?" |

## If something fails
| Problem | Do |
|---|---|
| 3D is slow or missing | switch Quality to Low, or stay in 2D: it shows the same data |
| A run will not start ("too many runs") | Run history, stop an old run |
| The API window shows errors | close both windows, run `scripts\start-demo.cmd` again |
| Docker or the database fails | the Docker stack is not needed for the CLI demo below |
| Nothing works | play the recorded video |

### Without database or browser: sumo-gui from the command line
In `backend` with the venv active:
```powershell
python -m synchro.cli -v run --network synchro_town --scenario rush_hour --mode adaptive --seed 2026 --duration 420 --incident ambulance:eb_p3_j3:120:300 --gui --speed 3x
python -m synchro.cli compare --network synchro_town --scenario rush_hour --seed 2026 --duration 900
```
The first shows the ambulance wave in sumo-gui with each reason in the terminal; the second prints the
fixed-versus-adaptive table.
