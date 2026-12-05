/** What generated objects must keep clear of, in a grid so that thousands of checks stay quick. */
import type { XY } from '@/map/geometry';

import { pointInPolygon, pointSegmentDistance, segmentPolygonDistance } from './planar';

/** A thick segment: nothing may come within `radius` of the line from a to b. */
export interface Capsule {
  readonly a: XY;
  readonly b: XY;
  readonly radius: number;
}

const CELL = 40;

export class CapsuleGrid {
  private readonly cells = new Map<string, Capsule[]>();
  private readonly areas: (readonly XY[])[] = [];

  add(capsule: Capsule): void {
    this.visit(capsule.a, capsule.b, capsule.radius, (key) => {
      const list = this.cells.get(key);
      if (list) list.push(capsule);
      else this.cells.set(key, [capsule]);
    });
  }

  /** Add a filled polygon: its inside is as forbidden as the strip around its outline. */
  addArea(polygon: readonly XY[], radius: number): void {
    this.areas.push(polygon);
    polygon.forEach((a, i) => {
      this.add({ a, b: polygon[(i + 1) % polygon.length] ?? a, radius });
    });
  }

  hitsPolygon(polygon: readonly XY[]): boolean {
    const xs = polygon.map((p) => p[0]);
    const ys = polygon.map((p) => p[1]);
    // wholly inside an area: no outline is near, so containment has to be asked separately
    const first = polygon[0];
    if (first && this.areas.some((area) => pointInPolygon(first, area))) return true;
    return this.some(
      [Math.min(...xs), Math.min(...ys)],
      [Math.max(...xs), Math.max(...ys)],
      (c) => segmentPolygonDistance(c.a, c.b, polygon) < c.radius || pointInPolygon(c.a, polygon),
    );
  }

  hitsCircle(centre: XY, radius: number): boolean {
    if (this.areas.some((area) => pointInPolygon(centre, area))) return true;
    return this.some(
      [centre[0] - radius, centre[1] - radius],
      [centre[0] + radius, centre[1] + radius],
      (c) => pointSegmentDistance(centre, c.a, c.b) < c.radius + radius,
    );
  }

  private some(low: XY, high: XY, test: (c: Capsule) => boolean): boolean {
    let found = false;
    this.visit(low, high, 0, (key) => {
      found ||= this.cells.get(key)?.some(test) ?? false;
    });
    return found;
  }

  private visit(a: XY, b: XY, margin: number, each: (key: string) => void): void {
    const from = (u: number, v: number) => Math.floor((Math.min(u, v) - margin) / CELL);
    const to = (u: number, v: number) => Math.floor((Math.max(u, v) + margin) / CELL);
    for (let i = from(a[0], b[0]); i <= to(a[0], b[0]); i += 1) {
      for (let j = from(a[1], b[1]); j <= to(a[1], b[1]); j += 1) each(`${i}:${j}`);
    }
  }
}
