/** The geometry payload read as roads: lanes with their index, width and neighbours. */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';

import {
  dot,
  frameAt,
  leftOf,
  pointInPolygon,
  pointLineDistance,
  polylineLength,
  sub,
} from './planar';

export const SIDEWALK_WIDTH = 2;

export interface RoadLane {
  readonly id: string;
  readonly edge: string;
  /** SUMO lane index: 0 is the kerb (left-most) lane. */
  readonly index: number;
  readonly width: number;
  readonly line: readonly XY[];
  readonly length: number;
  readonly footpath: boolean;
  readonly oneWay: boolean;
  readonly school: boolean;
}

export interface JunctionArea {
  readonly id: string;
  readonly tlsId: string | null;
  readonly shape: readonly XY[];
}

export interface RoadModel {
  readonly lanes: readonly RoadLane[];
  readonly carLanes: readonly RoadLane[];
  readonly junctions: readonly JunctionArea[];
  /** Car lanes of each edge, kerb lane first. */
  readonly edges: ReadonlyMap<string, readonly RoadLane[]>;
}

const models = new WeakMap<Geometry, RoadModel>();

/** Built once per geometry object. */
export function roadModel(geometry: Geometry): RoadModel {
  let model = models.get(geometry);
  if (!model) {
    model = buildRoadModel(geometry);
    models.set(geometry, model);
  }
  return model;
}

function buildRoadModel(geometry: Geometry): RoadModel {
  const lanes = geometry.lanes.map((lane): RoadLane => {
    const line = lane.shape.map(xy);
    return {
      id: lane.id,
      edge: lane.edge,
      index: Number(lane.id.slice(lane.id.lastIndexOf('_') + 1)),
      width: lane.width,
      line,
      length: polylineLength(line),
      footpath: !lane.allow.includes('passenger'),
      oneWay: lane.one_way,
      school: lane.school_zone,
    };
  });
  const carLanes = lanes.filter((l) => !l.footpath);
  const edges = new Map<string, RoadLane[]>();
  for (const lane of carLanes) {
    const list = edges.get(lane.edge) ?? [];
    list.push(lane);
    edges.set(lane.edge, list);
  }
  for (const list of edges.values()) list.sort((a, b) => a.index - b.index);
  const junctions = geometry.junctions.map((j) => ({
    id: j.id,
    tlsId: j.tls_id,
    shape: j.shape.map(xy),
  }));
  return { lanes, carLanes, junctions, edges };
}

/** Whether a point is on asphalt: a car lane or a junction surface. */
export function onRoad(model: RoadModel, point: XY, slack = 0.05): boolean {
  return (
    model.carLanes.some((l) => pointLineDistance(point, l.line) < l.width / 2 - slack) ||
    model.junctions.some((j) => j.shape.length > 2 && pointInPolygon(point, j.shape))
  );
}

export interface Opposite {
  readonly lane: RoadLane;
  /** Clear space between the two lane edges, metres. */
  readonly gap: number;
}

/** The lane of the opposing direction on the right-hand side of `lane`, if there is one. */
export function opposite(model: RoadModel, lane: RoadLane): Opposite | null {
  const here = frameAt(lane.line, lane.length / 2);
  const left = leftOf(here.direction);
  let best: Opposite | null = null;
  for (const other of model.carLanes) {
    if (other.edge === lane.edge) continue;
    const distance = pointLineDistance(here.point, other.line);
    const gap = distance - (lane.width + other.width) / 2;
    if (gap > 4 || (best && gap >= best.gap)) continue;
    // find the nearby part of the other lane and compare directions and sides
    let nearest = frameAt(other.line, 0);
    for (let s = 0; s <= other.length; s += 2) {
      const candidate = frameAt(other.line, s);
      if (
        Math.hypot(...sub(candidate.point, here.point)) <
        Math.hypot(...sub(nearest.point, here.point))
      )
        nearest = candidate;
    }
    if (dot(nearest.direction, here.direction) > -0.7) continue;
    if (dot(sub(nearest.point, here.point), left) > 0) continue; // on the left: not oncoming
    best = { lane: other, gap };
  }
  return best;
}
