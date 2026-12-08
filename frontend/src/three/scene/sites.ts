/** Where the office and school buildings stand: set back from the kerb, facing their road. */
import type { Geometry } from '@/api/types';
import type { XY } from '@/map/geometry';

const SETBACK_M = 16; // behind the car park
/** Ordinary buildings closer than this to a place are not drawn. */
export const CLEAR_M = 20;

export interface Site {
  readonly type: 'office' | 'school';
  readonly centre: XY;
  /** Unit vector along the road. */
  readonly direction: XY;
}

export function placeSites(geometry: Geometry): Site[] {
  return (geometry.places ?? []).map((p) => {
    const radians = (p.angle * Math.PI) / 180;
    const direction: XY = [Math.sin(radians), Math.cos(radians)];
    // left of travel is the kerb side in left-hand traffic
    const centre: XY = [p.x - direction[1] * SETBACK_M, p.y + direction[0] * SETBACK_M];
    return { type: p.type, centre, direction };
  });
}

export const nearASite = (sites: readonly Site[], [x, y]: XY): boolean =>
  sites.some((s) => Math.hypot(s.centre[0] - x, s.centre[1] - y) < CLEAR_M);

/** "3 offices, 3 schools", or "" for a map without any. */
export function placeSummary(geometry: Geometry): string {
  return (['office', 'school'] as const)
    .map((type) => {
      const n = (geometry.places ?? []).filter((p) => p.type === type).length;
      return n ? `${n} ${type}${n === 1 ? '' : 's'}` : '';
    })
    .filter(Boolean)
    .join(', ');
}
