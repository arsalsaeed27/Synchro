/** Strips and dashes cut from a polyline, as convex polygons in SUMO coordinates. */
import type { XY } from '@/map/geometry';

import { add, frameAt, leftOf, offsetLine, polylineLength, rectangle, scale } from './planar';

export type Polygon = readonly XY[];

/** A band of `width` metres centred on the line, one quadrilateral per segment. */
export function ribbon(line: readonly XY[], width: number): Polygon[] {
  return band(offsetLine(line, width / 2), offsetLine(line, -width / 2));
}

export function band(left: readonly XY[], right: readonly XY[]): Polygon[] {
  const quads: Polygon[] = [];
  for (let i = 1; i < left.length; i += 1) {
    quads.push([left[i - 1], left[i], right[i], right[i - 1]] as XY[]);
  }
  return quads;
}

/** Dashes of `dash` metres every `dash + gap` metres along the line. */
export function dashes(
  line: readonly XY[],
  dash: number,
  gap: number,
  thickness: number,
): Polygon[] {
  const result: Polygon[] = [];
  const total = polylineLength(line);
  for (let from = gap / 2; from + dash <= total; from += dash + gap) {
    const { point, direction } = frameAt(line, from + dash / 2);
    result.push(rectangle(point, direction, dash, thickness));
  }
  return result;
}

/** A flat arrow pointing along the lane: a shaft and a triangle. */
export function arrow(line: readonly XY[], at: number): Polygon[] {
  const { point, direction } = frameAt(line, at);
  const left = leftOf(direction);
  const tip = add(point, scale(direction, 2.2));
  const neck = add(point, scale(direction, 0.6));
  return [
    rectangle(add(point, scale(direction, -0.7)), direction, 2.6, 0.3),
    [tip, add(neck, scale(left, 0.8)), add(neck, scale(left, -0.8))],
  ];
}
