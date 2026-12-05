import {
  NOBODY,
  crossingsOf,
  stepWalk,
  walkProgress,
  writePedestrians,
  type Crossing,
  type WalkState,
} from '@/three/scene/pedestrians';

import { realGeometry } from './networks';

const crossing: Crossing = { a: [0, 0], b: [6.5, 0], width: 4, tlsId: 'J2' };
const at = (t: number, walkGreen: boolean, waiting: number) => ({
  t,
  walkGreen,
  waiting,
  crossingLength: 6.5,
});

describe('pedestrians', () => {
  it('finds the crossing of synchro_town at School Chowk and none elsewhere', () => {
    expect(crossingsOf(realGeometry('synchro_town'))).toMatchObject([{ tlsId: 'J2' }]);
    expect(crossingsOf(realGeometry('murree_road'))).toEqual([]);
  });

  it('sends exactly those who were waiting when WALK turns green', () => {
    let state: WalkState = NOBODY;
    state = stepWalk(state, at(10, false, 3));
    state = stepWalk(state, at(12, false, 5));
    expect(state.walkers).toBe(0);
    state = stepWalk(state, at(20, true, 0)); // the queue empties as they leave
    expect(state).toMatchObject({ walkers: 5, since: 20 });
    expect(walkProgress(state, 22.5, 6.5)).toBeCloseTo(0.5);
    state = stepWalk(state, at(23, true, 0));
    expect(state.walkers).toBe(5); // not restarted while the phase stays green
    state = stepWalk(state, at(26, true, 0));
    expect(state).toMatchObject({ walkers: 0, since: null, served: true });
  });

  it('shows nobody crossing when nobody waited', () => {
    expect(stepWalk(NOBODY, at(5, true, 0))).toMatchObject({ walkers: 0, since: null });
  });

  it('stands waiting figures off the road and walkers on the crossing', () => {
    const out = new Float32Array(60);
    expect(writePedestrians(crossing, 2, 2, 0.5, out)).toBe(4);
    const xs = [0, 1, 2, 3].map((i) => out[i * 3] ?? 0);
    expect(xs[0]).toBeCloseTo(3.25); // walking from a, half way
    expect(xs[1]).toBeCloseTo(3.25); // walking from b
    expect(xs[2]).toBeLessThan(0); // waiting before a
    expect(xs[3]).toBeGreaterThan(6.5); // waiting beyond b
  });
});
