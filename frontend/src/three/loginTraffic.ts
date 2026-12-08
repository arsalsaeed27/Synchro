/**
 * The login page's decorative traffic: cars drive straight through the town, queue behind each
 * other and wait at red on a simple two-phase cycle. Not a simulation and never measured.
 */
import type { Geometry } from '@/api/types';
import type { Signal } from '@/live/messages';
import type { XY } from '@/map/geometry';

// [road in, road out, lane]: every road here is straight, so each path is one straight line
const PATHS: readonly (readonly [from: string, to: string, lane: number])[] = [
  ['eb_w_p1', 'eb_j3_e', 0],
  ['eb_w_p1', 'eb_j3_e', 1],
  ['wb_e_j3', 'wb_j1_w', 0],
  ['wb_e_j3', 'wb_j1_w', 1],
  ['j2n_in', 'j2s_out', 0],
  ['j2s_in', 'j2n_out', 0],
  ['j1n_in', 'j1s_out', 0],
  ['j1s_in', 'j1n_out', 0],
  ['j3n_in', 'j3s_out', 0],
];

const ROAD_SPEED = 11; // m/s, about 40 km/h
const SPACING = 32; // one car per this many metres of road
const HEADWAY = 7.5; // bumper to bumper plus a car length
const GREEN_SEC = 9;
const YELLOW_SEC = 2;
const HALF_CYCLE = GREEN_SEC + YELLOW_SEC + 1;

const CAR_LENGTH = 5;

interface Stop {
  readonly junction: string;
  readonly at: number; // the stop line, metres along the route
  readonly clear: number; // where the road on the far side begins
  readonly axis: 'E–W' | 'N–S';
}

export interface Route {
  readonly points: readonly XY[];
  readonly length: number;
  readonly stops: readonly Stop[];
}

export interface Car {
  readonly key: number; // stays with the car, so it keeps its look
  distance: number;
  lap: number;
}

/** What every junction shows at a given second. */
export function signalAt(seconds: number): { phase: Stop['axis']; stage: 'G' | 'Y' | 'R' } {
  const t = seconds % (2 * HALF_CYCLE);
  const phase = t < HALF_CYCLE ? 'E–W' : 'N–S';
  const into = t % HALF_CYCLE;
  const stage = into < GREEN_SEC ? 'G' : into < GREEN_SEC + YELLOW_SEC ? 'Y' : 'R';
  return { phase, stage };
}

/** The same, in the shape the signal lamps read. */
export function signalsAt(geometry: Geometry, seconds: number): Record<string, Signal> {
  const now = signalAt(seconds);
  return Object.fromEntries(geometry.tls.map((t) => [t.id, now as unknown as Signal]));
}

const carLanes = (geometry: Geometry, edge: string) =>
  geometry.lanes.filter((l) => l.edge === edge && l.allow.includes('passenger'));

function route(geometry: Geometry, from: string, to: string, lane: number): Route {
  const entry = carLanes(geometry, from)[lane]?.shape ?? [];
  const exit = carLanes(geometry, to)[0]?.shape ?? [];
  // the last piece of the entry lane gives the line (the first may be a taper)
  const [ax = 0, ay = 0] = entry[entry.length - 2] ?? [];
  const [bx = 0, by = 0] = entry[entry.length - 1] ?? [];
  const norm = Math.hypot(bx - ax, by - ay) || 1;
  const [dx, dy] = [(bx - ax) / norm, (by - ay) / norm];
  const along = (x: number, y: number) => (x - ax) * dx + (y - ay) * dy;
  const aside = (x: number, y: number) => Math.abs((x - ax) * dy - (y - ay) * dx);
  const [sx = 0, sy = 0] = entry[0] ?? [];
  const [ex = 0, ey = 0] = exit[exit.length - 1] ?? [];
  const first = along(sx, sy);
  const length = Math.max(1, along(ex, ey) - first);
  const at = (d: number): XY => [ax + dx * (first + d), ay + dy * (first + d)];
  const axis = Math.abs(dx) > Math.abs(dy) ? 'E–W' : 'N–S';

  const stops: Stop[] = [];
  for (const junction of geometry.junctions) {
    if (!junction.tls_id) continue;
    const corners = junction.shape.map(([x = 0, y = 0]) => ({
      d: along(x, y) - first,
      side: aside(x, y),
    }));
    const near = Math.min(...corners.map((c) => c.side));
    const wide = Math.max(...corners.map((c) => c.side));
    const lo = Math.min(...corners.map((c) => c.d));
    const hi = Math.max(...corners.map((c) => c.d));
    if (near < 14 && wide < 60 && lo > 0 && hi < length) {
      stops.push({ junction: junction.tls_id, axis, at: lo - 1, clear: hi + 1 });
    }
  }
  stops.sort((a, b) => a.at - b.at);
  return { points: [at(0), at(length)], length, stops };
}

export const drivingRoutes = (geometry: Geometry): Route[] =>
  PATHS.map(([from, to, lane]) => route(geometry, from, to, lane));

/** Cars spread along a route, none of them inside a junction. */
export const initialCars = (r: Route, firstKey: number): Car[] =>
  Array.from({ length: Math.max(1, Math.floor(r.length / SPACING)) }, (_, i) => ({
    key: firstKey + i,
    distance: i * SPACING,
    lap: 0,
  })).filter((car) =>
    r.stops.every((s) => car.distance <= s.at || car.distance >= s.clear + CAR_LENGTH),
  );

/** Which directions have a car inside each junction. */
function occupied(routes: readonly Route[], cars: readonly Car[][]): Map<string, Set<string>> {
  const inside = new Map<string, Set<string>>();
  routes.forEach((r, i) => {
    for (const car of cars[i] ?? []) {
      for (const s of r.stops) {
        if (car.distance > s.at && car.distance < s.clear + CAR_LENGTH) {
          inside.set(s.junction, (inside.get(s.junction) ?? new Set()).add(s.axis));
        }
      }
    }
  });
  return inside;
}

/**
 * Move every car on by `dt` seconds, in place. A car crosses its stop line only on green, with no
 * crossing traffic left in the junction and room on the far side, so cars never meet.
 */
export function advance(
  routes: readonly Route[],
  cars: Car[][],
  seconds: number,
  dt: number,
): void {
  const { phase, stage } = signalAt(seconds);
  const inside = occupied(routes, cars);
  routes.forEach((r, i) => {
    const list = cars[i] ?? [];
    list.sort((a, b) => b.distance - a.distance);
    let ahead = Infinity;
    for (const car of list) {
      let limit = ahead - HEADWAY;
      const stop = r.stops.find((s) => s.at >= car.distance);
      if (stop) {
        const crossing = [...(inside.get(stop.junction) ?? [])].some((a) => a !== stop.axis);
        const go =
          stop.axis === phase && stage === 'G' && !crossing && ahead - HEADWAY >= stop.clear;
        if (!go) limit = Math.min(limit, stop.at);
      }
      car.distance = Math.max(car.distance, Math.min(car.distance + ROAD_SPEED * dt, limit));
      if (stop && car.distance > stop.at) {
        inside.set(stop.junction, (inside.get(stop.junction) ?? new Set()).add(stop.axis));
      }
      ahead = car.distance;
    }
    const first = list[0];
    const last = list[list.length - 1];
    // leaving the map: come back in at the start once there is room
    if (first && last && first.distance >= r.length - 0.5 && last.distance > HEADWAY) {
      first.distance = 0;
      first.lap += 1;
    }
  });
}

/** The point at a distance along a route (clamped to its ends). */
function pointAt({ points }: Route, distance: number): XY {
  let left = Math.max(0, distance);
  for (let i = 1; i < points.length; i += 1) {
    const [ax, ay] = points[i - 1] ?? [0, 0];
    const [bx, by] = points[i] ?? [0, 0];
    const step = Math.hypot(bx - ax, by - ay);
    if (step > 0 && (left <= step || i === points.length - 1)) {
      const k = Math.min(1, left / step);
      return [ax + (bx - ax) * k, ay + (by - ay) * k];
    }
    left -= step;
  }
  return points[0] ?? [0, 0];
}

/**
 * Front-bumper position and SUMO heading (clockwise from north). The heading runs from the car's
 * rear to its front, so a bend turns the car gradually instead of swinging it sideways.
 */
export function poseOnRoute(r: Route, distance: number): { x: number; y: number; angle: number } {
  const [x, y] = pointAt(r, distance);
  const front = pointAt(r, Math.max(CAR_LENGTH, distance));
  const rear = pointAt(r, Math.max(CAR_LENGTH, distance) - CAR_LENGTH);
  const angle = (Math.atan2(front[0] - rear[0], front[1] - rear[1]) * 180) / Math.PI;
  return { x, y, angle };
}
