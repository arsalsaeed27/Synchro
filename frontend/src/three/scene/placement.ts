/**
 * Where buildings, trees and street lamps stand. Pure and seeded: the same geometry, seed and
 * density always give the same city. Nothing may touch a road, sidewalk or junction, or cross a
 * camera preset's line of sight.
 */
import type { Geometry } from '@/api/types';
import type { XY } from '@/map/geometry';

import { sightPoses } from '../cameraPresets';
import { CapsuleGrid } from './obstacles';
import { add, frameAt, leftOf, rectangle, scale, sub } from './planar';
import { SIDEWALK_WIDTH, roadModel, type RoadLane, type RoadModel } from './roadModel';
import { between, pick, seeded, type Rng } from './rng';

// SC: immutability — scene data is readonly: built once, then only read by the renderer
export interface Building {
  readonly centre: XY;
  /** Unit vector along the facade (the road it faces). */
  readonly direction: XY;
  readonly width: number;
  readonly depth: number;
  readonly height: number;
  readonly colour: string;
  readonly kind: 'house' | 'school';
  /** Shop sign colour; null for no shop front. */
  readonly shop: string | null;
}

export interface Tree {
  readonly at: XY;
  readonly radius: number;
}

export interface Lamp {
  readonly at: XY;
  /** Unit vector from the lamp towards its road. */
  readonly towards: XY;
}

export interface Environment {
  readonly buildings: readonly Building[];
  readonly trees: readonly Tree[];
  readonly lamps: readonly Lamp[];
}

export interface PlacementOptions {
  readonly seed?: number;
  /** Share of candidate spots that are used, 0 to 1. */
  readonly density?: number;
}

export const SEED = 2026;
export const LAMP_RADIUS = 0.35;
const CLEARANCE = 0.3;

const FACADES = ['#e8dcc4', '#d9cbb0', '#cfd3d6', '#e6d2c0', '#f1e6d2', '#c9c2b5'] as const;
const SIGNS = ['#d94b3d', '#2f7ed8', '#f2a93b', '#2fa36b', '#8e44ad', '#e85d9c'] as const;

/** Everything built over the road network, plus the camera sight lines as no-go strips. */
function obstacles(geometry: Geometry, model: RoadModel) {
  const roads = new CapsuleGrid();
  for (const lane of model.lanes) {
    const radius = lane.width / 2 + SIDEWALK_WIDTH + CLEARANCE;
    for (let i = 1; i < lane.line.length; i += 1) {
      roads.add({ a: lane.line[i - 1] ?? [0, 0], b: lane.line[i] ?? [0, 0], radius });
    }
  }
  for (const junction of model.junctions) {
    if (junction.shape.length > 2) roads.addArea(junction.shape, SIDEWALK_WIDTH);
  }
  for (const stop of geometry.bus_stops) {
    const lane = model.lanes.find((l) => l.id === stop.lane);
    if (!lane) continue;
    const a = frameAt(lane.line, stop.start).point;
    roads.add({ a, b: frameAt(lane.line, stop.end).point, radius: lane.width / 2 + 4 });
  }
  return roads;
}

/** Ground tracks of the sight lines, each only as far as the line is lower than `height`. */
function sightBlocked(geometry: Geometry) {
  const poses = sightPoses(geometry).map(({ position, target }) => ({
    from: [position[0], -position[2]] as XY,
    to: [target[0], -target[2]] as XY,
    high: position[1],
    low: target[1],
  }));
  return (footprint: readonly XY[], height: number): boolean =>
    poses.some(({ from, to, high, low }) => {
      // the line of sight is below the roof only for the last part, towards the target
      const start = Math.max(0, 1 - (height + 1 - low) / (high - low));
      if (start >= 1) return false;
      const grid = new CapsuleGrid();
      grid.add({ a: add(from, scale(sub(to, from), start)), b: to, radius: 2.5 });
      return grid.hitsPolygon(footprint);
    });
}

/** Spots along the kerb side of every road: a point beside the lane, `offset` beyond its edge. */
function* roadside(model: RoadModel, rng: Rng, step: () => number, offset: () => number) {
  for (const lanes of model.edges.values()) {
    const lane: RoadLane | undefined = lanes[0];
    if (!lane) continue;
    for (let s = between(rng, 4, 12); s < lane.length - 3; s += step()) {
      const { point, direction } = frameAt(lane.line, s);
      const left = leftOf(direction);
      const away = lane.width / 2 + SIDEWALK_WIDTH + offset();
      yield { point: add(point, scale(left, away)), direction, left, lane, s };
    }
  }
}

export function placeEnvironment(geometry: Geometry, options: PlacementOptions = {}): Environment {
  const { seed = SEED, density = 1 } = options;
  const model = roadModel(geometry);
  const roads = obstacles(geometry, model);
  const blocksView = sightBlocked(geometry);
  const taken = new CapsuleGrid(); // outlines and footprints of what has been placed
  const buildings: Building[] = [];
  const lamps: Lamp[] = [];
  const trees: Tree[] = [];
  const hasShops = geometry.bus_stops.length > 0; // the town centres, not the test junction

  const placeBuilding = (building: Building): boolean => {
    const { centre, direction, width, depth, height } = building;
    // the shop sign sticks out a little: keep that clear too
    const footprint = rectangle(centre, direction, width + 0.4, depth + 1);
    if (roads.hitsPolygon(footprint) || taken.hitsPolygon(footprint)) return false;
    if (blocksView(footprint, height + 2)) return false;
    taken.addArea(footprint, 0.8);
    buildings.push(building);
    return true;
  };

  // the school first, so that it gets a good spot beside the school zone
  const schoolLane = model.carLanes.find((l) => l.school && l.index <= 1);
  if (schoolLane) {
    search: for (const setback of [20, 26, 34, 46]) {
      for (let s = schoolLane.length * 0.6; s > 20; s -= 15) {
        const { point, direction } = frameAt(schoolLane.line, s);
        const centre = add(point, scale(leftOf(direction), setback));
        const school = { centre, direction, width: 34, depth: 16, height: 8 };
        if (placeBuilding({ ...school, colour: '#d9775b', kind: 'school', shop: null }))
          break search;
      }
    }
  }

  const rng = seeded(seed);
  for (const spot of roadside(
    model,
    rng,
    () => 32,
    () => 0.9,
  )) {
    // lamps keep their even spacing at every density
    if (roads.hitsCircle(spot.point, LAMP_RADIUS) || taken.hitsCircle(spot.point, LAMP_RADIUS)) {
      continue;
    }
    lamps.push({ at: spot.point, towards: scale(spot.left, -1) });
    taken.add({ a: spot.point, b: spot.point, radius: LAMP_RADIUS });
  }

  const street = seeded(seed + 1);
  for (const row of [0, 1]) {
    for (const spot of roadside(
      model,
      street,
      () => between(street, 17, 27),
      () => 0,
    )) {
      // draw every random number before deciding, so density does not change the shapes
      const width = between(street, 10, 18);
      const depth = between(street, 9, 15);
      const height = between(street, 5, row === 0 ? 14 : 20);
      const setback = (row === 0 ? 6 : 30) + between(street, 0, 4) + depth / 2;
      const colour = pick(street, FACADES);
      const sign = pick(street, SIGNS);
      const shop = hasShops && row === 0 && street() < 0.4 ? sign : null;
      const chance = street();
      if (chance > density * (row === 0 ? 0.95 : 0.55)) continue;
      const centre = add(spot.point, scale(spot.left, setback));
      placeBuilding({
        centre,
        direction: spot.direction,
        width,
        depth,
        height,
        colour,
        kind: 'house',
        shop,
      });
    }
  }

  const green = seeded(seed + 2);
  const placeTree = (at: XY, radius: number, chance: number) => {
    if (chance > density) return;
    if (roads.hitsCircle(at, radius) || taken.hitsCircle(at, radius)) return;
    trees.push({ at, radius });
    taken.add({ a: at, b: at, radius });
  };
  for (const spot of roadside(
    model,
    green,
    () => between(green, 10, 16),
    () => 3.2,
  )) {
    placeTree(spot.point, between(green, 1.5, 2.4), green() / 0.85);
  }
  // scattered trees further from the roads
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
  const count = Math.min(900, Math.round(((maxX - minX + 200) * (maxY - minY + 200)) / 2500));
  for (let i = 0; i < count; i += 1) {
    const at: XY = [between(green, minX - 100, maxX + 100), between(green, minY - 100, maxY + 100)];
    placeTree(at, between(green, 1.6, 3), green());
  }

  return { buildings, trees, lamps };
}

/** The footprint of a building as drawn (without the clearance used while placing). */
export const footprint = (b: Building): XY[] => rectangle(b.centre, b.direction, b.width, b.depth);
