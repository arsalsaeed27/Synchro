import { describe, expect, it } from 'vitest';

import { bodyAngle, extend, type Point } from '@/three/vehicles/bodyAngle';

/** A bus driving north, then turning east along a corner (SUMO: x east, y north). */
function drive(path: Point[]): Point[] {
  const trail: Point[] = [];
  for (const p of path) extend(trail, p);
  return trail;
}

describe('body angle of a turning vehicle', () => {
  it("keeps SUMO's heading on a straight road", () => {
    const trail = drive(Array.from({ length: 30 }, (_, i) => ({ x: 0, y: i })));
    expect(bodyAngle(trail, { x: 0, y: 29 }, 10, 0)).toBe(0);
  });

  it('points a long vehicle along its path, not along the front tangent, in a corner', () => {
    // 20 m north, then a quarter circle of radius 6 to the east; the front is at the end
    const north = Array.from({ length: 20 }, (_, i) => ({ x: 0, y: i }));
    const arc = Array.from({ length: 10 }, (_, i) => {
      const a = ((i + 1) / 10) * (Math.PI / 2);
      return { x: 6 - 6 * Math.cos(a), y: 19 + 6 * Math.sin(a) };
    });
    const trail = drive([...north, ...arc]);
    const front = trail[trail.length - 1] as Point;
    const tangent = 90; // the front already points east
    const angle = bodyAngle(trail, front, 10, tangent);
    expect(angle).toBeGreaterThan(20); // the body leans back towards the way it came
    expect(angle).toBeLessThan(tangent - 15); // so it is not drawn straight along the tangent
  });

  it('uses the tangent until there is history', () => {
    expect(bodyAngle([], { x: 0, y: 0 }, 10, 37)).toBe(37);
  });
});
