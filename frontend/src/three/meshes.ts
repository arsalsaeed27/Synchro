/** Turn flat SUMO polygons into Three.js buffer geometry. */
import { BufferGeometry, Float32BufferAttribute, ShapeUtils, Vector2 } from 'three';

import type { XY } from '@/map/geometry';

import { toScene } from './coords';
import type { Polygon } from './scene/shapes';

function build(positions: number[], normals: number[]): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new Float32BufferAttribute(normals, 3));
  geometry.computeBoundingSphere();
  return geometry;
}

/** All polygons as one upward-facing surface at `height` (one draw call). */
export function flatGeometry(polygons: readonly Polygon[], height: number): BufferGeometry {
  const positions: number[] = [];
  const normals: number[] = [];
  for (const polygon of polygons) {
    const contour = polygon.map(([x, y]) => new Vector2(x, y));
    for (const triangle of ShapeUtils.triangulateShape(contour, [])) {
      const [a, b, c] = triangle.map((i) => polygon[i] ?? [0, 0]) as [XY, XY, XY];
      // counter-clockwise in SUMO coordinates is counter-clockwise seen from above
      const turn = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      for (const point of turn >= 0 ? [a, b, c] : [a, c, b]) {
        positions.push(...toScene(point[0], point[1], height));
        normals.push(0, 1, 0);
      }
    }
  }
  return build(positions, normals);
}

/** Vertical faces (kerbs) under each edge, from `low` to `high`. */
export function wallGeometry(
  edges: readonly (readonly [XY, XY])[],
  low: number,
  high: number,
): BufferGeometry {
  const positions: number[] = [];
  const normals: number[] = [];
  for (const [a, b] of edges) {
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const normal: [number, number, number] = [-(b[1] - a[1]) / length, 0, -(b[0] - a[0]) / length];
    const corners = [
      toScene(a[0], a[1], low),
      toScene(b[0], b[1], low),
      toScene(b[0], b[1], high),
      toScene(a[0], a[1], high),
    ];
    for (const i of [0, 1, 2, 0, 2, 3]) {
      positions.push(...(corners[i] ?? [0, 0, 0]));
      normals.push(...normal);
    }
  }
  return build(positions, normals);
}
