/** Where the office and school buildings stand: set back from the kerb, facing their road. */
import type { Geometry } from '@/api/types';
import type { XY } from '@/map/geometry';
import type { NavTarget } from '@/navigation/store';

const SETBACK_M = 16; // behind the car park
/** Ordinary buildings closer than this to a place are not drawn. */
export const CLEAR_M = 20;

export interface Site {
  readonly type: 'office' | 'school';
  readonly name: string;
  /** The kerb in front: where cars turn in. */
  readonly door: XY;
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
    return { type: p.type, name: p.name, door: [p.x, p.y] as XY, centre, direction };
  });
}

export const nearASite = (sites: readonly Site[], [x, y]: XY): boolean =>
  sites.some((s) => Math.hypot(s.centre[0] - x, s.centre[1] - y) < CLEAR_M);

/** Clicking a place flies there; clicking the same one again goes back. */
export function siteClick(
  site: Site,
  open: string | null,
): { target: NavTarget; open: string | null } {
  if (open === site.name) return { target: { kind: 'back' }, open: null };
  const place = {
    id: `site-${site.name}`,
    kind: 'school' as const,
    label: site.name,
    centre: site.door,
    direction: site.direction,
    radius: 30,
  };
  return { target: { kind: 'place', place }, open: site.name };
}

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
