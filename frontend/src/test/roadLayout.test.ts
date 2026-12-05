import type { Geometry } from '@/api/types';
import { projector } from '@/map/geometry';
import { forwardInScene, headingToRotationY, toScene } from '@/three/coords';
import { frameAt, mean, offsetLine, pointInPolygon } from '@/three/scene/planar';
import { roadLayout } from '@/three/scene/roadLayout';
import { onRoad, opposite, roadModel } from '@/three/scene/roadModel';

import { NETWORKS, realGeometry } from './networks';

describe('scene coordinates', () => {
  it('maps SUMO (x east, y north) to (x, height, -y)', () => {
    expect(toScene(10, 20)).toEqual([10, 0, -20]);
    expect(toScene(10, 20, 3)).toEqual([10, 3, -20]);
  });

  it.each([
    [0, 0, -1], // north
    [90, 1, 0], // east
    [180, 0, 1], // south
    [270, -1, 0], // west
  ])('heading %i drives towards (%i, %i) and the model turns to match', (angle, x, z) => {
    const [fx, fz] = forwardInScene(angle);
    expect(fx).toBeCloseTo(x);
    expect(fz).toBeCloseTo(z);
    // rotating the model's nose (0, 0, -1) about the up axis must give the same direction
    const r = headingToRotationY(angle);
    expect(-Math.sin(r)).toBeCloseTo(x);
    expect(-Math.cos(r)).toBeCloseTo(z);
  });

  it('shows the same traffic sides as the 2D view', () => {
    const town = realGeometry('synchro_town');
    const lanes = roadModel(town).carLanes;
    const heights = (edge: string) => {
      const point = frameAt(lanes.find((l) => l.edge === edge)?.line ?? [], 20).point;
      return { map: projector(town.bounds)(...point)[1], scene: toScene(...point)[2] };
    };
    const east = heights('eb_p2_j2');
    const west = heights('wb_j2_p1');
    // in both views the eastbound lane is on the north side: higher on the map, more -z in 3D
    expect(east.map).toBeLessThan(west.map);
    expect(east.scene).toBeLessThan(west.scene);
  });
});

describe('road layout', () => {
  it.each(NETWORKS)('draws every car lane of %s', (name) => {
    const geometry = realGeometry(name);
    const layout = roadLayout(geometry);
    expect(layout.asphalt.length).toBeGreaterThanOrEqual(roadModel(geometry).carLanes.length);
    expect(layout.sidewalks.length).toBeGreaterThan(50);
    expect(layout.white.length).toBeGreaterThan(50);
    expect(layout.shelters).toHaveLength(geometry.bus_stops.length);
    const all = [layout.asphalt, layout.sidewalks, layout.white, layout.yellow, layout.medians];
    expect(all.flat(2).every((p) => p.every(Number.isFinite))).toBe(true);
  });

  it.each(NETWORKS)('never lays a generated sidewalk over a road in %s', (name) => {
    const geometry = realGeometry(name);
    const model = roadModel(geometry);
    const footpaths = model.lanes.filter((l) => l.footpath).length;
    const generated = roadLayout(geometry).sidewalks.filter((quad) => quad.length === 4);
    const covering = generated
      .slice(0, generated.length - footpaths)
      .filter((quad) => onRoad(model, mean(quad), 0.2));
    expect(covering).toHaveLength(0);
  });

  it('knows where the median is and which side the oncoming lane is on', () => {
    const model = roadModel(realGeometry('synchro_town'));
    const centre = model.edges.get('eb_p2_j2')?.at(-1);
    if (!centre) throw new Error('lane');
    const facing = opposite(model, centre);
    expect(facing?.lane.edge.startsWith('wb_')).toBe(true);
    expect(facing?.gap).toBeCloseTo(2, 0);
    expect(roadLayout(realGeometry('synchro_town')).medians.length).toBeGreaterThan(0);
  });

  it('copes with a network without crossings, stops or one-way streets', () => {
    const demo: Geometry = realGeometry('demo_junction');
    expect(demo.crossings).toHaveLength(0);
    expect(roadLayout(demo).shelters).toHaveLength(0);
    expect(roadLayout(demo).schoolSigns).toHaveLength(0);
  });

  it('offsets to the left of the direction of travel', () => {
    expect(
      offsetLine(
        [
          [0, 0],
          [10, 0],
        ],
        2,
      ),
    ).toEqual([
      [0, 2],
      [10, 2],
    ]);
    expect(
      pointInPolygon(
        [1, 1],
        [
          [0, 0],
          [4, 0],
          [4, 4],
          [0, 4],
        ],
      ),
    ).toBe(true);
  });
});
