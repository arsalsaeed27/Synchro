# Automatic incidents, current schedule (2026-12-09)

> Regenerated on 2026-12-09 with the current code and network (`compare --all` and `compare --all --auto-incidents`,
> seed 2026, 3600 s, run on one machine). Every figure below is in `docs/results/comparison-seed2026.json` or
> `docs/results/comparison-incidents-seed2026.json`. The schedule is the automatic one (road works, breakdown,
> accident; design changes 104-105); local rain and smog are not part of it.

**These numbers are for one seed (2026) and one schedule per network. They are not averages.**

Average waiting time in seconds, against the clear runs in `comparison-seed2026.json`.

| Network | Scenario | Fixed clear | Fixed incidents | Adaptive clear | Adaptive incidents | Adaptive vs fixed |
|---|---|---|---|---|---|---|
| demo_junction | ROUTINE | 13.6 | 14.6 | 4.8 | 5.4 | -62.8% |
| demo_junction | RUSH_HOUR | 18.6 | 45.5 | 7.6 | 8.2 | -81.9% |
| demo_junction | SCHOOL_DISMISSAL | 13.6 | 14.6 | 4.8 | 5.4 | -62.8% |
| demo_junction | UNEVEN | 16.5 | 18.7 | 5.5 | 6.2 | -67.0% |
| synchro_town | ROUTINE | 27.4 | 25.7 | 9.1 | 9.1 | -64.5% |
| synchro_town | RUSH_HOUR | 53.5 | 60.0 | 26.0 | 25.9 | -56.9% |
| synchro_town | SCHOOL_DISMISSAL | 34.9 | 31.7 | 18.1 | 18.6 | -41.4% |
| synchro_town | UNEVEN | 35.2 | 36.8 | 11.1 | 12.0 | -67.4% |
| murree_road | ROUTINE | 35.4 | 36.6 | 13.2 | 13.1 | -64.2% |
| murree_road | RUSH_HOUR | 49.0 | 58.4 | 15.9 | 17.9 | -69.3% |
| murree_road | SCHOOL_DISMISSAL | 35.4 | 36.6 | 13.2 | 13.1 | -64.2% |
| murree_road | UNEVEN | 37.5 | 40.2 | 12.8 | 13.7 | -65.9% |

## Notes
- No vehicle is teleported (`time-to-teleport -1`), so a jam is shown as it is.
- Incidents overlap, so no figure here belongs to a single incident. For one incident at a time,
  with a no-incident control, see [f4-incidents.md](f4-incidents.md).
