/** Flat geometry in SUMO coordinates (x east, y north). No Three.js here, so it is easy to test. */
import type { XY } from '@/map/geometry';

export const add = (a: XY, b: XY): XY => [a[0] + b[0], a[1] + b[1]];
export const sub = (a: XY, b: XY): XY => [a[0] - b[0], a[1] - b[1]];
export const scale = (a: XY, k: number): XY => [a[0] * k, a[1] * k];
export const dot = (a: XY, b: XY): number => a[0] * b[0] + a[1] * b[1];
export const length = (a: XY): number => Math.hypot(a[0], a[1]);
export const unit = (a: XY): XY => {
  const l = length(a);
  return l ? [a[0] / l, a[1] / l] : [1, 0];
};
/** The left-hand side of a direction of travel (eastbound: north). */
export const leftOf = (direction: XY): XY => [-direction[1], direction[0]];
export const mean = (points: readonly XY[]): XY =>
  scale(
    points.reduce<XY>((sum, p) => add(sum, p), [0, 0]),
    1 / Math.max(1, points.length),
  );

export function polylineLength(line: readonly XY[]): number {
  let total = 0;
  for (let i = 1; i < line.length; i += 1)
    total += length(sub(line[i] ?? [0, 0], line[i - 1] ?? [0, 0]));
  return total;
}

/** Point and unit direction at `distance` metres along a polyline. */
export function frameAt(line: readonly XY[], distance: number): { point: XY; direction: XY } {
  let left = Math.max(0, distance);
  let result = { point: line[0] ?? ([0, 0] as XY), direction: [1, 0] as XY };
  for (let i = 1; i < line.length; i += 1) {
    const a = line[i - 1] ?? [0, 0];
    const b = line[i] ?? [0, 0];
    const step = length(sub(b, a));
    if (step === 0) continue;
    const direction = unit(sub(b, a));
    result = { point: add(a, scale(direction, Math.min(left, step))), direction };
    if (left <= step) break;
    left -= step;
  }
  return result;
}

/** Move a polyline `offset` metres to its left (negative: to its right). */
export function offsetLine(line: readonly XY[], offset: number): XY[] {
  return line.map((point, i) => {
    const before = i > 0 ? unit(sub(point, line[i - 1] ?? point)) : null;
    const after = i < line.length - 1 ? unit(sub(line[i + 1] ?? point, point)) : null;
    const a = leftOf(before ?? after ?? [1, 0]);
    const b = leftOf(after ?? before ?? [1, 0]);
    const miter = unit(add(a, b));
    // widen at a bend so the strip keeps its width, but never more than twice
    return add(point, scale(miter, offset / Math.max(0.5, dot(miter, a))));
  });
}

export function pointSegmentDistance(p: XY, a: XY, b: XY): number {
  const ab = sub(b, a);
  const l2 = dot(ab, ab);
  const t = l2 ? Math.min(1, Math.max(0, dot(sub(p, a), ab) / l2)) : 0;
  return length(sub(p, add(a, scale(ab, t))));
}

export function pointLineDistance(p: XY, line: readonly XY[]): number {
  let best = Infinity;
  for (let i = 1; i < line.length; i += 1) {
    best = Math.min(best, pointSegmentDistance(p, line[i - 1] ?? p, line[i] ?? p));
  }
  return best;
}

export function pointInPolygon(p: XY, polygon: readonly XY[]): boolean {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const a = polygon[i] ?? [0, 0];
    const b = polygon[j] ?? [0, 0];
    if (a[1] > p[1] !== b[1] > p[1]) {
      if (p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
  }
  return inside;
}

const cross = (o: XY, a: XY, b: XY): number =>
  (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);

export function segmentsCross(a: XY, b: XY, c: XY, d: XY): boolean {
  return cross(a, b, c) * cross(a, b, d) < 0 && cross(c, d, a) * cross(c, d, b) < 0;
}

/** Shortest distance between a segment and a polygon; 0 when they touch or overlap. */
export function segmentPolygonDistance(a: XY, b: XY, polygon: readonly XY[]): number {
  if (pointInPolygon(a, polygon) || pointInPolygon(b, polygon)) return 0;
  let best = Infinity;
  for (let i = 0; i < polygon.length; i += 1) {
    const c = polygon[i] ?? a;
    const d = polygon[(i + 1) % polygon.length] ?? a;
    if (segmentsCross(a, b, c, d)) return 0;
    best = Math.min(
      best,
      pointSegmentDistance(c, a, b),
      pointSegmentDistance(a, c, d),
      pointSegmentDistance(b, c, d),
    );
  }
  return best;
}

/** Corners of a rectangle centred at `centre`, `width` along `direction`, `depth` across it. */
export function rectangle(centre: XY, direction: XY, width: number, depth: number): XY[] {
  const u = scale(unit(direction), width / 2);
  const v = scale(leftOf(unit(direction)), depth / 2);
  return [
    add(add(centre, u), v),
    add(sub(centre, u), v),
    sub(sub(centre, u), v),
    sub(add(centre, u), v),
  ];
}
