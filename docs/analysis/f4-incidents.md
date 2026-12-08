# F4 Incidents: before / during / after, one incident at a time

synchro_town rush hour, seed 2026. **One seed.** Each row is a separate 1200 s run with a single incident at 450 s.
NO_INCIDENT is the control: the same windows with nothing happening. Rush hour builds up by itself, so read every row against it.
Windows: 5 min before the start, the incident, 5 min after its end. In brackets: change
during and after, against before. An ambulance incident ends when it arrives.
Wait and travel are means of the trips finishing in a window, so short incidents show late.

| Incident | Control | Lasted (s) | Wait (s) | Queue (veh) | Travel (s) |
|---|---|---|---|---|---|
| NO_INCIDENT | FIXED_TIMER | 180 | 32.7 / 51.5 / 60.2 (57.2%, 84.0%) | 42.7 / 48.1 / 47.1 (12.7%, 10.3%) | 99.5 / 124.8 / 133.8 (25.4%, 34.5%) |
| NO_INCIDENT | ADAPTIVE | 180 | 12.3 / 12.0 / 11.9 (-2.9%, -3.7%) | 15.2 / 12.3 / 13.7 (-19.0%, -10.2%) | 77.0 / 80.0 / 74.9 (3.9%, -2.7%) |
| BREAKDOWN | FIXED_TIMER | 180 | 32.7 / 50.0 / 62.0 (52.8%, 89.5%) | 42.7 / 49.2 / 47.8 (15.2%, 11.9%) | 99.5 / 122.6 / 134.5 (23.1%, 35.1%) |
| BREAKDOWN | ADAPTIVE | 180 | 12.3 / 13.6 / 10.9 (10.0%, -12.0%) | 15.2 / 14.8 / 11.6 (-2.6%, -23.6%) | 77.0 / 82.2 / 73.6 (6.8%, -4.4%) |
| ACCIDENT | FIXED_TIMER | 180 | 32.7 / 50.0 / 64.0 (52.9%, 95.5%) | 42.7 / 49.4 / 47.9 (15.7%, 12.1%) | 99.5 / 122.7 / 137.2 (23.3%, 37.9%) |
| ACCIDENT | ADAPTIVE | 180 | 12.3 / 13.2 / 13.4 (6.7%, 8.6%) | 15.2 / 14.9 / 15.3 (-2.2%, 0.7%) | 77.0 / 81.3 / 78.0 (5.7%, 1.3%) |
| ROAD_BLOCKAGE | FIXED_TIMER | 60 | 32.7 / 47.6 / 57.6 (45.3%, 76.0%) | 42.7 / 35.7 / 54.1 (-16.5%, 26.8%) | 99.5 / 115.3 / 131.6 (15.9%, 32.2%) |
| ROAD_BLOCKAGE | ADAPTIVE | 60 | 12.3 / 14.8 / 12.2 (20.2%, -1.1%) | 15.2 / 13.2 / 12.8 (-13.5%, -16.0%) | 77.0 / 81.6 / 78.5 (6.1%, 2.0%) |
| DEMAND_SURGE | FIXED_TIMER | 180 | 32.7 / 50.5 / 76.7 (54.4%, 134.3%) | 42.7 / 56.6 / 54.9 (32.5%, 28.5%) | 99.5 / 123.4 / 151.9 (24.0%, 52.6%) |
| DEMAND_SURGE | ADAPTIVE | 180 | 12.3 / 14.6 / 30.7 (17.8%, 148.7%) | 15.2 / 25.2 / 32.7 (65.6%, 114.9%) | 77.0 / 85.9 / 106.2 (11.6%, 38.0%) |
| EMERGENCY_VEHICLE | FIXED_TIMER | 136 | 32.7 / 41.4 / 70.9 (26.4%, 116.5%) | 42.7 / 49.4 / 53.9 (15.6%, 26.2%) | 99.5 / 106.1 / 148.6 (6.6%, 49.3%) |
| EMERGENCY_VEHICLE | ADAPTIVE | 73 | 12.3 / 14.6 / 12.1 (18.1%, -1.9%) | 15.2 / 14.2 / 11.7 (-6.4%, -23.2%) | 77.0 / 81.8 / 77.8 (6.3%, 1.1%) |
| RAIN | FIXED_TIMER | 180 | 32.7 / 51.1 / 62.3 (56.1%, 90.3%) | 42.7 / 47.8 / 54.7 (11.9%, 28.0%) | 99.5 / 138.8 / 142.7 (39.4%, 43.3%) |
| RAIN | ADAPTIVE | 180 | 12.3 / 12.2 / 10.7 (-1.2%, -13.7%) | 15.2 / 12.7 / 12.6 (-16.5%, -17.1%) | 77.0 / 96.9 / 78.0 (25.9%, 1.4%) |
