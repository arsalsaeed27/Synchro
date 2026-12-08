# Short synchro_town with turning traffic (2026-12-08)

Average waiting time in seconds; seed 2026, 3600 s, `compare --all`.

| Network | Scenario | Fixed old | Fixed new | Adaptive old | Adaptive new | Adaptive vs fixed (new) |
|---|---|---|---|---|---|---|
| demo_junction | ROUTINE | 13.6 | 13.6 | 4.8 | 4.8 | -64.5% |
| demo_junction | RUSH_HOUR | 18.6 | 18.6 | 7.6 | 7.6 | -58.9% |
| demo_junction | SCHOOL_DISMISSAL | 13.6 | 13.6 | 4.8 | 4.8 | -64.5% |
| demo_junction | UNEVEN | 16.5 | 16.5 | 5.5 | 5.5 | -66.8% |
| synchro_town | ROUTINE | 47.5 | 27.1 | 13.6 | 7.5 | -72.5% |
| synchro_town | RUSH_HOUR | 143.4 | 46.6 | 32.2 | 12.7 | -72.8% |
| synchro_town | SCHOOL_DISMISSAL | 49.2 | 28.4 | 21.4 | 11.0 | -61.2% |
| synchro_town | UNEVEN | 64.6 | 38.5 | 12.6 | 8.4 | -78.1% |
| murree_road | ROUTINE | 35.4 | 35.4 | 13.2 | 13.2 | -62.6% |
| murree_road | RUSH_HOUR | 49.0 | 49.0 | 15.9 | 15.9 | -67.6% |
| murree_road | SCHOOL_DISMISSAL | 35.4 | 35.4 | 13.2 | 13.2 | -62.6% |
| murree_road | UNEVEN | 37.5 | 37.5 | 12.8 | 12.8 | -65.8% |

## What changed
- synchro_town: signals 110 m apart (was 400 m), seeded turn choice (60/20/17/3 % straight/left/right/U),
  free left turns, U-turn links. No teleports in its four scenarios.
- Adaptive stays clearly better; on rush hour the wait is 12.7 s against 46.6 s.
- The drop in town waiting times mixes several causes (free left turns, different origin-destination
  pattern, shorter roads). They were not measured separately, so old and new town figures are not
  a like-for-like comparison of the controllers.

## How these numbers were obtained
- synchro_town: rerun. The values in `docs/results/comparison-seed2026.json` come from the printed
  tables of that run (1 decimal for times, 2 for queues).
- demo_junction: unchanged network; the rerun printed the same waiting times as before.
- murree_road: unchanged network; the rerun was stopped early to save time, so the earlier values are
  carried over.

## Not updated
`optimised-baseline.md`, the report drafts and HANDOFF.md still quote the old synchro_town figures.
