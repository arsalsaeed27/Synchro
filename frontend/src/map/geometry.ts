/** Pure geometry for the top-down view. */
import type { Geometry } from '@/api/types';
import { roadNames } from './roadName';

export type XY = readonly [number, number];

export const xy = (point: readonly number[]): XY => [point[0] ?? 0, point[1] ?? 0];

/**
 * SUMO metres (x east, y NORTH) to drawing metres (x right, y DOWN) with the origin at the top
 * left of the network. Flipping y here only undoes the screen's downward axis, so nothing is
 * mirrored: east stays right, north stays up and left-hand traffic keeps to its left.
 */
export function projector(bounds: readonly number[]): (x: number, y: number) => XY {
  const [minX = 0, , , maxY = 0] = bounds;
  return (x, y) => [x - minX, maxY - y];
}

export function size(bounds: readonly number[]): XY {
  const [minX = 0, minY = 0, maxX = 1, maxY = 1] = bounds;
  return [Math.max(1, maxX - minX), Math.max(1, maxY - minY)];
}

/** Scale and offset that centre the whole network in a viewport of `width` × `height` pixels. */
export function fit(bounds: readonly number[], width: number, height: number, margin = 16) {
  const [w, h] = size(bounds);
  const scale = Math.max(0.01, Math.min((width - 2 * margin) / w, (height - 2 * margin) / h));
  return { scale, x: (width - w * scale) / 2, y: (height - h * scale) / 2 };
}

/** Point and heading (radians, canvas convention) at `distance` metres along a polyline. */
export function along(shape: readonly XY[], distance: number): { point: XY; angle: number } {
  let left = Math.max(0, distance);
  let result = { point: shape[0] ?? ([0, 0] as XY), angle: 0 };
  for (let i = 1; i < shape.length; i += 1) {
    const [ax, ay] = shape[i - 1] ?? [0, 0];
    const [bx, by] = shape[i] ?? [0, 0];
    const length = Math.hypot(bx - ax, by - ay);
    const angle = Math.atan2(by - ay, bx - ax);
    const part = length ? Math.min(1, left / length) : 0;
    result = { point: [ax + (bx - ax) * part, ay + (by - ay) * part], angle };
    if (left <= length) break;
    left -= length;
  }
  return result;
}

/** The part of a polyline between two distances from its start. */
export function slice(shape: readonly XY[], from: number, to: number): XY[] {
  const points = [along(shape, from).point];
  let travelled = 0;
  for (let i = 1; i < shape.length; i += 1) {
    const [ax, ay] = shape[i - 1] ?? [0, 0];
    const [bx, by] = shape[i] ?? [0, 0];
    travelled += Math.hypot(bx - ax, by - ay);
    if (travelled > from && travelled < to) points.push([bx, by]);
  }
  points.push(along(shape, to).point);
  return points;
}

export const isFootpath = (allow: readonly string[]): boolean =>
  allow.length === 1 && allow[0] === 'pedestrian';

export interface Road {
  readonly edge: string;
  readonly name: string | null;
  /** Readable description, shown instead of the id. */
  readonly label: string;
  /** SUMO lane indices open to cars (0 = kerb side). */
  readonly carLanes: readonly number[];
}

/** The edges a user can target with an incident: those with at least one car lane. */
export function roads(geometry: Geometry): Road[] {
  const byEdge = new Map<string, { name: string | null; carLanes: number[] }>();
  for (const lane of geometry.lanes) {
    if (!lane.allow.includes('passenger')) continue;
    const road = byEdge.get(lane.edge) ?? { name: lane.name, carLanes: [] };
    road.carLanes.push(Number(lane.id.slice(lane.id.lastIndexOf('_') + 1)));
    byEdge.set(lane.edge, road);
  }
  const names = roadNames(geometry);
  return [...byEdge]
    .map(([edge, road]) => ({ edge, ...road, label: names.get(edge) ?? edge }))
    .sort((a, b) => a.label.localeCompare(b.label));
}
