# F4 Incidents: before / during / after, one incident at a time

synchro_town rush hour, seed 2026. **One seed.** Each row is a separate 1200 s run with a single incident at 450 s.
NO_INCIDENT is the control: the same windows with nothing happening. Rush hour builds up by itself, so read every row against it.
Windows: 5 min before the start, the incident, 5 min after its end. In brackets: change
during and after, against before. An ambulance incident ends when it arrives.
Wait and travel are means of the trips finishing in a window, so short incidents show late.

| Incident | Control | Lasted (s) | Wait (s) | Queue (veh) | Travel (s) |
|---|---|---|---|---|---|
| NO_INCIDENT | FIXED_TIMER | 180 | 36.5 / 45.4 / 66.0 (24.4%, 81.0%) | 24.4 / 28.1 / 31.3 (15.2%, 28.2%) | 136.8 / 150.0 / 178.1 (9.7%, 30.2%) |
| NO_INCIDENT | ADAPTIVE | 180 | 17.4 / 21.3 / 42.6 (22.9%, 145.5%) | 8.4 / 13.3 / 12.9 (58.7%, 53.8%) | 115.0 / 122.7 / 153.6 (6.7%, 33.5%) |
| BREAKDOWN | FIXED_TIMER | 180 | 36.5 / 48.0 / 64.6 (31.6%, 77.1%) | 24.4 / 28.0 / 33.4 (14.8%, 37.0%) | 136.8 / 153.4 / 177.2 (12.1%, 29.6%) |
| BREAKDOWN | ADAPTIVE | 180 | 17.4 / 19.5 / 42.0 (12.2%, 142.0%) | 8.4 / 14.3 / 12.6 (71.2%, 50.9%) | 115.0 / 119.6 / 152.7 (4.0%, 32.8%) |
| ACCIDENT | FIXED_TIMER | 142 | 36.5 / 48.3 / 59.3 (32.4%, 62.8%) | 24.4 / 26.5 / 34.9 (8.5%, 43.2%) | 136.8 / 154.7 / 171.8 (13.1%, 25.6%) |
| ACCIDENT | ADAPTIVE | 142 | 17.4 / 18.2 / 40.3 (4.7%, 131.9%) | 8.4 / 13.4 / 13.3 (60.1%, 58.5%) | 115.0 / 119.4 / 147.5 (3.8%, 28.3%) |
| ROAD_WORKS | FIXED_TIMER | 60 | 36.5 / 44.6 / 51.9 (22.2%, 42.4%) | 24.4 / 23.8 / 32.3 (-2.3%, 32.5%) | 136.8 / 152.1 / 158.9 (11.2%, 16.2%) |
| ROAD_WORKS | ADAPTIVE | 60 | 17.4 / 17.6 / 34.4 (1.2%, 97.9%) | 8.4 / 16.0 / 15.2 (91.2%, 81.2%) | 115.0 / 117.0 / 142.2 (1.8%, 23.7%) |
| DEMAND_SURGE | FIXED_TIMER | 180 | 36.5 / 44.1 / 82.6 (21.1%, 126.5%) | 24.4 / 42.3 / 47.6 (73.5%, 95.1%) | 136.8 / 148.7 / 193.3 (8.7%, 41.3%) |
| DEMAND_SURGE | ADAPTIVE | 180 | 17.4 / 18.1 / 43.4 (4.0%, 149.9%) | 8.4 / 18.7 / 16.6 (123.1%, 98.0%) | 115.0 / 116.7 / 149.8 (1.4%, 30.2%) |
| EMERGENCY_VEHICLE | FIXED_TIMER | 61 | 36.5 / 43.1 / 54.9 (18.1%, 50.6%) | 24.4 / 24.7 / 33.5 (1.3%, 37.4%) | 136.8 / 149.1 / 163.1 (9.0%, 19.3%) |
| EMERGENCY_VEHICLE | ADAPTIVE | 56 | 17.4 / 17.9 / 30.2 (3.1%, 73.8%) | 8.4 / 11.3 / 13.5 (35.4%, 60.9%) | 115.0 / 119.9 / 135.8 (4.2%, 18.1%) |
| RAIN | FIXED_TIMER | 180 | 36.5 / 46.9 / 62.0 (28.6%, 70.0%) | 24.4 / 27.5 / 40.4 (12.7%, 65.5%) | 136.8 / 166.9 / 182.9 (22.1%, 33.8%) |
| RAIN | ADAPTIVE | 180 | 17.4 / 18.7 / 34.5 (7.9%, 98.7%) | 8.4 / 10.8 / 12.4 (29.4%, 48.5%) | 115.0 / 134.6 / 151.9 (17.0%, 32.0%) |
