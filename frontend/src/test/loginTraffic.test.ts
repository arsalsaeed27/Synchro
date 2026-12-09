import { describe, expect, it } from 'vitest';

import { advance, drivingRoutes, initialCars, poseOnRoute } from '@/three/loginTraffic';

import { realGeometry } from './networks';

/** Points along a car's body, from the front bumper backwards. */
function body(pose: { x: number; y: number; angle: number }): [number, number][] {
  const radians = (pose.angle * Math.PI) / 180;
  return [0, 1.1, 2.2, 3.3, 4.4].map((back) => [
    pose.x - Math.sin(radians) * back,
    pose.y - Math.cos(radians) * back,
  ]);
}

describe('login page traffic', () => {
  it('never lets two cars touch, over five minutes, and keeps moving', () => {
    const routes = drivingRoutes(realGeometry('synchro_town'));
    const cars = routes.map((r, i) => initialCars(r, i * 100));
    const dt = 0.1;
    let closest = Infinity;
    for (let step = 1; step <= 3000; step += 1) {
      advance(routes, cars, step * dt, dt);
      if (step % 3 !== 0) continue;
      const bodies = routes.flatMap((r, i) =>
        (cars[i] ?? []).map((c) => body(poseOnRoute(r, c.distance))),
      );
      bodies.forEach((a, i) => {
        for (const b of bodies.slice(i + 1)) {
          for (const [ax, ay] of a) {
            for (const [bx, by] of b) closest = Math.min(closest, Math.hypot(ax - bx, ay - by));
          }
        }
      });
    }
    expect(closest).toBeGreaterThan(2); // wider than the widest car body drawn here
    // no gridlock: most cars have been round at least once
    const laps = cars.flat().map((c) => c.lap);
    expect(laps.filter((lap) => lap > 0).length).toBeGreaterThan(laps.length / 2);
  }, 180000);
});
