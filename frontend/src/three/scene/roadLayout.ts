/**
 * Everything flat that is drawn for a network, as data: surfaces, markings, kerbs, crossings and
 * street furniture positions. Pure: the same geometry always gives the same layout.
 */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';

import {
  add,
  frameAt,
  leftOf,
  offsetLine,
  pointInPolygon,
  pointSegmentDistance,
  rectangle,
  scale,
  sub,
  unit,
  length,
} from './planar';
import {
  SIDEWALK_WIDTH,
  onRoad,
  opposite,
  roadModel,
  type RoadLane,
  type RoadModel,
} from './roadModel';
import { arrow, band, dashes, ribbon, type Polygon } from './shapes';

export interface Post {
  readonly point: XY;
  /** Direction of travel of the road beside it. */
  readonly direction: XY;
}

export interface RoadLayout {
  readonly asphalt: readonly Polygon[];
  readonly junctions: readonly Polygon[];
  readonly sidewalks: readonly Polygon[];
  /** Road-side edge of each sidewalk piece, for the vertical kerb face. */
  readonly kerbs: readonly (readonly [XY, XY])[];
  readonly medians: readonly Polygon[];
  readonly white: readonly Polygon[];
  readonly yellow: readonly Polygon[];
  readonly shelters: readonly Post[];
  readonly schoolSigns: readonly Post[];
}

const LINE = 0.15;

/** Sidewalk beside a lane, cut wherever it would cover a road or a junction. */
function sidewalk(model: RoadModel, lane: RoadLane, side: 1 | -1) {
  const quads: Polygon[] = [];
  const kerbs: [XY, XY][] = [];
  const steps = Math.max(1, Math.ceil(lane.length / 2));
  const samples = Array.from({ length: steps + 1 }, (_, i) =>
    frameAt(lane.line, (lane.length * i) / steps),
  );
  const at = (i: number, off: number): XY => {
    const sample = samples[i] ?? samples[0];
    if (!sample) return [0, 0];
    return add(sample.point, scale(leftOf(sample.direction), side * off));
  };
  const inner = lane.width / 2;
  const outer = inner + SIDEWALK_WIDTH;
  for (let i = 1; i <= steps; i += 1) {
    const quad = [at(i - 1, outer), at(i, outer), at(i, inner), at(i - 1, inner)];
    const probes = [...quad, at(i - 1, inner + 1), at(i, inner + 1)];
    if (probes.some((p) => onRoad(model, p))) continue;
    quads.push(quad);
    kerbs.push([at(i - 1, inner), at(i, inner)]);
  }
  return { quads, kerbs };
}

function stopLine(model: RoadModel, lane: RoadLane): Polygon | null {
  const end = lane.line.at(-1);
  if (!end) return null;
  const signalled = model.junctions.some(
    (j) =>
      j.tlsId !== null &&
      (pointInPolygon(end, j.shape) ||
        j.shape.some(
          (p, i) => pointSegmentDistance(end, p, j.shape[(i + 1) % j.shape.length] ?? p) < 1.5,
        )),
  );
  if (!signalled) return null;
  const { point, direction } = frameAt(lane.line, Math.max(0, lane.length - 0.6));
  return rectangle(point, direction, 0.45, lane.width - 0.2);
}

export function roadLayout(geometry: Geometry): RoadLayout {
  const model = roadModel(geometry);
  const asphalt: Polygon[] = [];
  const sidewalks: Polygon[] = [];
  const kerbs: (readonly [XY, XY])[] = [];
  const medians: Polygon[] = [];
  const white: Polygon[] = [];
  const yellow: Polygon[] = [];

  const addWalk = (lane: RoadLane, side: 1 | -1) => {
    const walk = sidewalk(model, lane, side);
    sidewalks.push(...walk.quads);
    kerbs.push(...walk.kerbs);
  };

  for (const [edge, lanes] of model.edges) {
    const kerbLane = lanes[0];
    const centreLane = lanes.at(-1);
    if (!kerbLane || !centreLane) continue;
    for (const lane of lanes) {
      asphalt.push(...ribbon(lane.line, lane.width));
      const stop = stopLine(model, lane);
      if (stop) white.push(stop);
    }
    // between lanes of the same direction: dashed
    for (const lane of lanes.slice(0, -1)) {
      white.push(...dashes(offsetLine(lane.line, -lane.width / 2), 3, 4, LINE));
    }
    // kerb side: solid edge line and a sidewalk (unless the network already has a footpath there)
    white.push(...ribbon(offsetLine(kerbLane.line, kerbLane.width / 2 - 0.25), LINE));
    if (!model.lanes.some((l) => l.footpath && l.edge === edge)) addWalk(kerbLane, 1);

    const facing = opposite(model, centreLane);
    const rightEdge = offsetLine(centreLane.line, -centreLane.width / 2);
    if (facing && facing.gap < 0.5) {
      // one shared centre line: only one of the two directions draws it
      if (edge < facing.lane.edge) white.push(...dashes(rightEdge, 4, 2, LINE * 1.4));
    } else {
      white.push(...ribbon(offsetLine(rightEdge, 0.25), LINE));
      if (facing && edge < facing.lane.edge) {
        medians.push(...band(rightEdge, offsetLine(rightEdge, -facing.gap)));
      }
      if (!facing) addWalk(centreLane, -1);
    }
    if (kerbLane.school) {
      for (const lane of lanes) {
        yellow.push(...dashes(offsetLine(lane.line, lane.width / 2 - 0.5), 1.5, 1.5, 0.35));
        yellow.push(...dashes(offsetLine(lane.line, -lane.width / 2 + 0.5), 1.5, 1.5, 0.35));
      }
    }
    if (kerbLane.oneWay) {
      for (let at = 15; at < kerbLane.length - 8; at += 40) white.push(...arrow(kerbLane.line, at));
    }
  }

  // footpaths of the network itself are paved like sidewalks
  for (const lane of model.lanes.filter((l) => l.footpath)) {
    sidewalks.push(...ribbon(lane.line, lane.width));
  }

  for (const crossing of geometry.crossings) {
    const [a = [0, 0] as XY, b = [0, 0] as XY] = crossing.shape.map(xy);
    const walk = unit(sub(b, a));
    for (let s = 0.4; s < length(sub(b, a)); s += 1) {
      white.push(rectangle(add(a, scale(walk, s)), walk, 0.5, crossing.width));
    }
  }

  const post = (lane: RoadLane, at: number, offset: number): Post => {
    const { point, direction } = frameAt(lane.line, at);
    return { point: add(point, scale(leftOf(direction), lane.width / 2 + offset)), direction };
  };
  const byId = new Map(model.lanes.map((l) => [l.id, l]));
  const shelters = geometry.bus_stops.flatMap((stop) => {
    const lane = byId.get(stop.lane);
    if (!lane) return [];
    for (let s = stop.start; s < stop.end; s += 3) {
      const { point, direction } = frameAt(lane.line, s + 1);
      yellow.push(
        rectangle(add(point, scale(leftOf(direction), lane.width / 2 - 0.35)), direction, 2, 0.25),
      );
    }
    return [post(lane, (stop.start + stop.end) / 2, 1.3)];
  });
  const schoolSigns = [...model.edges.values()].flatMap((lanes) => {
    const lane = lanes[0];
    return lane?.school ? [post(lane, Math.min(lane.length - 5, 30), 2.6)] : [];
  });

  return {
    asphalt,
    junctions: model.junctions.filter((j) => j.shape.length > 2).map((j) => j.shape),
    sidewalks,
    kerbs,
    medians,
    white,
    yellow,
    shelters,
    schoolSigns,
  };
}
