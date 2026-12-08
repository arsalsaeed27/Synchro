import { afterEach, describe, expect, it, vi } from 'vitest';

import { cameraAt, PAN_PERIOD_SEC, PAN_REACH_M, prefersReducedMotion } from '@/three/loginCamera';

const home = [100, 40, -200] as const;
const right = [0.8, 0.6] as const;
const at = (seconds: number, still = false) => cameraAt(home, right, seconds, still);

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('login page camera', () => {
  it('pans left, then right, smoothly and without changing height', () => {
    expect(at(0)).toEqual([...home]);
    const quarter = at(PAN_PERIOD_SEC / 4); // furthest left
    expect(quarter[0]).toBeCloseTo(home[0] - right[0] * PAN_REACH_M);
    expect(at(PAN_PERIOD_SEC * 0.75)[0]).toBeCloseTo(home[0] + right[0] * PAN_REACH_M);
    for (let t = 0; t < PAN_PERIOD_SEC * 2; t += 0.5) {
      const [x, y] = at(t);
      expect(y).toBe(home[1]);
      expect(Math.abs(x - at(t + 0.5)[0])).toBeLessThan(1); // never jumps
    }
  });

  it('stays still when reduced motion is asked for', () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn((query: string) => ({ matches: query.includes('reduce') })),
    );
    expect(prefersReducedMotion()).toBe(true);
    for (const t of [0, 7, 15, 44]) expect(at(t, prefersReducedMotion())).toEqual([...home]);
  });
});
