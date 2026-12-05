import type { XY } from '@/map/geometry';
import { sightPoses } from '@/three/cameraPresets';
import { CapsuleGrid } from '@/three/scene/obstacles';
import {
  frameAt,
  pointInPolygon,
  pointLineDistance,
  polylineLength,
  rectangle,
} from '@/three/scene/planar';
import {
  LAMP_RADIUS,
  footprint,
  placeEnvironment,
  type Environment,
} from '@/three/scene/placement';
import { SIDEWALK_WIDTH, roadModel } from '@/three/scene/roadModel';

import { NETWORKS, realGeometry } from './networks';

/** Points covering a rectangle, about a metre apart, edges included. */
function fill(corners: readonly XY[]): XY[] {
  const [a, b, , d] = corners as [XY, XY, XY, XY];
  const nu = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]));
  const nv = Math.ceil(Math.hypot(d[0] - a[0], d[1] - a[1]));
  const points: XY[] = [];
  for (let i = 0; i <= nu; i += 1) {
    for (let j = 0; j <= nv; j += 1) {
      const [u, v] = [i / nu, j / nv];
      points.push([
        a[0] + (b[0] - a[0]) * u + (d[0] - a[0]) * v,
        a[1] + (b[1] - a[1]) * u + (d[1] - a[1]) * v,
      ]);
    }
  }
  return points;
}

/** Brute force, deliberately not the code that placed the objects. */
function overlaps(name: (typeof NETWORKS)[number], city: Environment) {
  const model = roadModel(realGeometry(name));
  const boxed = <T>(item: T, line: readonly XY[]) => {
    const xs = line.map((p) => p[0]);
    const ys = line.map((p) => p[1]);
    return { item, x: [Math.min(...xs), Math.max(...xs)], y: [Math.min(...ys), Math.max(...ys)] };
  };
  // skip what is far away, so that the brute force stays quick
  const near = (p: XY, box: ReturnType<typeof boxed>, reach: number): boolean =>
    p[0] >= (box.x[0] ?? 0) - reach &&
    p[0] <= (box.x[1] ?? 0) + reach &&
    p[1] >= (box.y[0] ?? 0) - reach &&
    p[1] <= (box.y[1] ?? 0) + reach;
  const lanes = model.lanes.map((lane) => boxed(lane, lane.line));
  const areas = model.junctions
    .filter((j) => j.shape.length > 2)
    .map((j) => boxed(j.shape, j.shape));
  const onPavement = (p: XY, margin: number): boolean =>
    lanes.some((box) => {
      const reach = box.item.width / 2 + SIDEWALK_WIDTH + margin;
      return near(p, box, reach) && pointLineDistance(p, box.item.line) < reach;
    }) || areas.some((box) => near(p, box, 0) && pointInPolygon(p, box.item));
  return {
    buildings: city.buildings.filter((b) => fill(footprint(b)).some((p) => onPavement(p, 0))),
    trees: city.trees.filter((t) => onPavement(t.at, t.radius)),
    lamps: city.lamps.filter((l) => onPavement(l.at, LAMP_RADIUS)),
  };
}

describe.each(NETWORKS)('environment of %s', (name) => {
  const city = placeEnvironment(realGeometry(name));

  it('has buildings, trees and lamps', () => {
    expect(city.buildings.length).toBeGreaterThan(20);
    expect(city.trees.length).toBeGreaterThan(30);
    expect(city.lamps.length).toBeGreaterThan(10);
  });

  it('puts nothing on a road, sidewalk or junction', () => {
    expect(overlaps(name, city)).toEqual({ buildings: [], trees: [], lamps: [] });
  });

  it('is the same every time, and different with another seed', () => {
    expect(placeEnvironment(realGeometry(name))).toEqual(city);
    expect(placeEnvironment(realGeometry(name), { seed: 7 })).not.toEqual(city);
  });

  it('places fewer things at a lower density', () => {
    const sparse = placeEnvironment(realGeometry(name), { density: 0.3 });
    expect(sparse.buildings.length).toBeLessThan(city.buildings.length * 0.7);
    expect(sparse.trees.length).toBeLessThan(city.trees.length * 0.7);
    const none = placeEnvironment(realGeometry(name), { density: 0 });
    expect(none.buildings.length).toBeLessThanOrEqual(1); // only the school
    expect(none.trees).toHaveLength(0);
  });

  it('keeps every camera sight line clear', () => {
    for (const { position, target } of sightPoses(realGeometry(name))) {
      const line: XY[] = [
        [position[0], -position[2]],
        [target[0], -target[2]],
      ];
      const total = polylineLength(line);
      for (let s = 0; s <= total; s += 1) {
        const p = frameAt(line, s).point;
        const eye = position[1] + (target[1] - position[1]) * (s / total);
        const blocking = city.buildings.filter(
          (b) => b.height > eye && pointInPolygon(p, footprint(b)),
        );
        expect(blocking).toEqual([]);
      }
    }
  });
});

describe('obstacle areas', () => {
  const square: XY[] = [
    [0, 0],
    [100, 0],
    [100, 100],
    [0, 100],
  ];

  it('forbids the inside of a large area, far from its outline', () => {
    const grid = new CapsuleGrid();
    grid.addArea(square, 2);
    expect(grid.hitsCircle([50, 50], 1)).toBe(true);
    expect(grid.hitsPolygon(rectangle([50, 50], [1, 0], 10, 10))).toBe(true);
    expect(grid.hitsCircle([120, 50], 1)).toBe(false);
  });
});

describe('landmarks', () => {
  it('builds the school beside the school zone of synchro_town only', () => {
    const school = (name: (typeof NETWORKS)[number]) =>
      placeEnvironment(realGeometry(name)).buildings.filter((b) => b.kind === 'school');
    const [found] = school('synchro_town');
    expect(school('synchro_town')).toHaveLength(1);
    const lane = roadModel(realGeometry('synchro_town')).carLanes.find((l) => l.school);
    expect(pointLineDistance(found?.centre ?? [0, 0], lane?.line ?? [])).toBeLessThan(50);
    expect(school('murree_road')).toHaveLength(0);
  });

  it.each([
    ['synchro_town', true],
    ['murree_road', true],
    ['demo_junction', false],
  ] as const)('has shop fronts in %s: %s', (name, shops) => {
    expect(placeEnvironment(realGeometry(name)).buildings.some((b) => b.shop !== null)).toBe(shops);
  });
});
