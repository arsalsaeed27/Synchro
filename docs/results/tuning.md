# Tuning record (M2, 2026-12-02)

All runs: 3600 s, SUMO 1.28.0. "Wait" = average accumulated waiting time per completed vehicle (s).
> synchro_town figures were updated on 2026-12-09 to the current network (`optimised-baseline.md`). The tuning narrative above them describes the earlier layout and its numbers were not rerun.
Full comparison tables for every network and scenario at seed 2026:
`docs/results/comparison-seed2026.json` (`python -m synchro.cli compare --all --json …`; two runs of
this command produced byte-identical files).

## Final controller parameters

| Parameter | Value | Changed in M2? |
|---|---|---|
| `w_q` (queue), `w_w` (wait / 10 s), `w_r` (arrivals) | 1.0, 0.5, 0.8 | no — Phase 2 defaults kept |
| Extension step, decision interval | 5 s, 5 s | no |
| Min / max green, yellow, all-red | 10 / 60 s, 3 s, 2 s | no |
| Fixed-timer baseline | 40 s per vehicle phase, 15 s WALK, 3 + 2 s clearance | no |
| Spillback threshold, green-wave bonus | 85 %, +20 % | new (spec values) |
| Pedestrian max wait | 60 s | new |
| Pre-emption distance, extension, pedestrian clearance | 150 m, +30 s, 8 s | new |

## Result against the target (adaptive + coordination at least 20 % less wait than fixed)

| Network | Scenario | Fixed | Adaptive | Change |
|---|---|---|---|---|
| synchro_town | RUSH_HOUR | 53.5 | 26.0 | −51 % |
| synchro_town | UNEVEN | 35.2 | 11.1 | −69 % |
| murree_road | RUSH_HOUR | 49.0 | 15.9 | −68 % |
| murree_road | UNEVEN | 37.5 | 12.8 | −66 % |

### How much of this is the baseline?
- The baseline is the specification's untuned plan (equal 40 s greens). Against a Webster-optimised
  fixed plan the gap narrows sharply (tested in M3, `docs/analysis/optimised-baseline.md`).
- At J2 the pre-timed plan serves the WALK phase every cycle even when nobody is waiting. Removing
  WALK from the fixed plan: RUSH_HOUR 115.8 s (adaptive still −72 %), UNEVEN 59.2 s (−79 %). So that
  is not where most of the gain comes from.
- The baseline was not changed to make it worse. The M2 network changes (side-road pockets, longer J2
  pocket, side demand × 0.75) apply to both controllers and made the fixed-timer runs better.

## Weight sensitivity (seed 2026; wait and change against fixed; no run teleported)

| w_q, w_w, w_r | town rush | town uneven | murree rush | murree uneven |
|---|---|---|---|---|
| **1.0, 0.5, 0.8** (kept) | 32.2 (−78 %) | 12.6 (−81 %) | 15.9 (−68 %) | 12.8 (−66 %) |
| 1.0, 0.0, 0.0 (queue only) | 32.6 | 17.5 | 18.8 | 15.0 |
| 1.0, 1.0, 0.8 | 30.4 | 12.6 | 16.0 | 12.7 |
| 1.0, 0.5, 0.0 (no arrivals) | 33.9 | 17.5 | 18.8 | 15.3 |
| 1.0, 0.5, 1.6 | 30.4 | 12.5 | 16.7 | 12.6 |

The arrivals term matters; beyond that the variants differ by under 2 s with no consistent winner,
so the Phase 2 defaults were kept rather than fitted to one seed.

## synchro_town grid-lock fix

Teleports (SUMO removing a vehicle stuck for 300 s) in RUSH_HOUR, seeds 2026 / 7 / 1:

| | before | after |
|---|---|---|
| fixed-timer | 10 / 8 / 9 | 5 / 2 / 5 |
| adaptive | 2 / 16 / 10 | 0 / 0 / 0 |

UNEVEN, SCHOOL_DISMISSAL and ROUTINE: zero teleports in both modes before and after.

Changes (design-changes row 21), found by sampling queues over time:
1. 45 m right-turn pockets on the single-lane side approaches — one waiting right-turner blocked the
   whole arm.
2. Westbound pocket at J2 lengthened to about 100 m — J2 westbound spilled back to J3.
3. Side-road demand × 0.75 for this network (seven side approaches). Main-road rates unchanged.
   Fixed-timer rush hour stays clearly congested (141–161 s average wait, max queue about 80).

Tried and rejected: moving the westbound wagon stop; lengthening only the J2 pocket; main-road demand
scaling (would have changed the preset's corridor rates).

## Coordination: before / after

Average wait of **main-road through vehicles** (the ones a green wave is meant for), adaptive without
and with coordination:

| Network, scenario, seed | without | with |
|---|---|---|
| town rush 2026 / 7 | 14.7 / 13.9 | 13.2 / 9.9 |
| town uneven 2026 / 7 | 12.6 / 13.0 | 9.1 / 9.0 |
| murree rush 2026 / 7 | 15.3 / 15.5 | 11.3 / 12.1 |
| murree uneven 2026 / 7 | 13.3 / 13.2 | 10.7 / 11.1 |

Overall average wait changes by less (between +0.9 s and −2.4 s).

**Spillback guard.** No link passes 85 % under the normal presets, so it never fires there. Experiment:
J3's eastbound approach closed from 900 s to 1500 s (synchro_town). The J2→J3 link filled
(95–107 %) and decisions carried `SPILLBACK GUARD`, including switches away from the blocked phase.
The measurable benefit was small: under RUSH_HOUR seed 2026 J2's E–W green share fell from 70 % to
58 %, but side-road queues (9.1 vs 9.2 veh) and overall wait (68.6 vs 69.4 s) did not improve; seed 7
showed no difference. SUMO already stops vehicles entering a full road, and the E–W phase still had
westbound demand.

## Emergency pre-emption

synchro_town, RUSH_HOUR, seed 2026, ambulance along the corridor from t = 300 s:

| | travel time | waiting |
|---|---|---|
| fixed-timer (no pre-emption) | 270 s | 126 s |
| adaptive with pre-emption | 107 s | 0 s |
