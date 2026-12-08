# Automatic incidents, current schedule (2026-12-08)

> Road works replaced road closure and the schedule is now 6 to 8 an hour (design changes 104-105).

> synchro_town now has office and school traffic (design change 103): new runs differ from these.

> Local rain and smog were added to the automatic schedule afterwards (design change 97) and are not
> included in these figures.

**These numbers are for one seed (2026) and one schedule per network. They are not averages.**

3600 s, `compare --all --auto-incidents`, 55 incidents per hour setting, up to 3 at once.
Average waiting time in seconds, against the clear runs in `comparison-seed2026.json`.

| Network | Scenario | Fixed clear | Fixed incidents | Adaptive clear | Adaptive incidents | Adaptive vs fixed |
|---|---|---|---|---|---|---|
| demo_junction | ROUTINE | 13.6 | 15.0 | 4.8 | 6.7 | -55.5% |
| demo_junction | RUSH_HOUR | 18.6 | 66.2 | 7.6 | 12.5 | -81.1% |
| demo_junction | SCHOOL_DISMISSAL | 13.6 | 15.0 | 4.8 | 6.7 | -55.5% |
| demo_junction | UNEVEN | 16.5 | 59.3 | 5.5 | 24.8 | -58.2% |
| synchro_town | ROUTINE | 27.1 | 33.1 | 7.5 | 9.6 | -71.1% |
| synchro_town | RUSH_HOUR | 46.6 | 102.4 | 12.7 | 20.6 | -79.9% |
| synchro_town | SCHOOL_DISMISSAL | 28.4 | 34.5 | 11.0 | 15.0 | -56.7% |
| synchro_town | UNEVEN | 38.5 | 70.2 | 8.4 | 12.6 | -82.0% |
| murree_road | ROUTINE | 35.4 | 41.1 | 13.2 | 14.8 | -64.0% |
| murree_road | RUSH_HOUR | 49.0 | 70.5 | 15.9 | 23.3 | -67.0% |
| murree_road | SCHOOL_DISMISSAL | 35.4 | 41.1 | 13.2 | 14.8 | -64.0% |
| murree_road | UNEVEN | 37.5 | 50.6 | 12.8 | 16.9 | -66.6% |

## Notes
- 50 teleports over all runs: vehicles SUMO moved after 300 s stuck. Heavy cases are somewhat
  understated because of them.
- demo_junction and synchro_town values come from the printed tables (1 decimal). murree_road was
  rerun after BUG-022, a crash on overlapping incidents, was fixed.
- Incidents overlap, so no figure here belongs to a single incident. For one incident at a time,
  with a no-incident control, see [f4-incidents.md](f4-incidents.md).
