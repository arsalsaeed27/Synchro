# Automatic incidents (2026-12-08)

> Measured with the earlier, sparse schedule (6 incidents an hour). The schedule is now much more
> frequent, so these figures no longer describe it; the comparison has not been rerun.

Average waiting time in seconds, seed 2026, 3600 s.
`compare --all --auto-incidents --json docs/results/comparison-incidents-seed2026.json`,
set against the clear runs in `comparison-seed2026.json`.

| Network | Scenario | Fixed clear | Fixed incidents | Added | Adaptive clear | Adaptive incidents | Added | Adaptive vs fixed, incidents |
|---|---|---|---|---|---|---|---|---|
| demo_junction | ROUTINE | 13.6 | 14.3 | +0.6 | 4.8 | 5.3 | +0.5 | -62.8% |
| demo_junction | RUSH_HOUR | 18.6 | 43.9 | +25.4 | 7.6 | 9.8 | +2.2 | -77.7% |
| demo_junction | SCHOOL_DISMISSAL | 13.6 | 14.3 | +0.6 | 4.8 | 5.3 | +0.5 | -62.8% |
| demo_junction | UNEVEN | 16.5 | 29.1 | +12.6 | 5.5 | 7.6 | +2.2 | -73.8% |
| synchro_town | ROUTINE | 27.1 | 28.4 | +1.3 | 7.5 | 7.3 | -0.2 | -74.5% |
| synchro_town | RUSH_HOUR | 46.6 | 70.2 | +23.6 | 12.7 | 13.8 | +1.1 | -80.3% |
| synchro_town | SCHOOL_DISMISSAL | 28.4 | 29.2 | +0.8 | 11.0 | 12.5 | +1.5 | -57.2% |
| synchro_town | UNEVEN | 38.5 | 69.2 | +30.7 | 8.4 | 8.4 | +0.0 | -87.8% |
| murree_road | ROUTINE | 35.4 | 35.9 | +0.5 | 13.2 | 13.8 | +0.6 | -61.5% |
| murree_road | RUSH_HOUR | 49.0 | 51.8 | +2.7 | 15.9 | 17.5 | +1.6 | -66.1% |
| murree_road | SCHOOL_DISMISSAL | 35.4 | 35.9 | +0.5 | 13.2 | 13.8 | +0.6 | -61.5% |
| murree_road | UNEVEN | 37.5 | 38.2 | +0.6 | 12.8 | 12.2 | -0.7 | -68.1% |

## Reading the table
- "Added" is the whole effect of the incident schedule: same network, demand and seed, the only
  difference being the incidents (rain included). With the new code, clear rush-hour runs of
  demo_junction and murree_road still give the earlier values.
- It is one seed and one schedule. It says what these incidents cost, not what incidents cost in general.
- A demand surge and an ambulance add vehicles, so vehicle counts differ slightly from the clear runs.
