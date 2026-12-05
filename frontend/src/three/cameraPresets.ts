/** Where the camera goes for each preset, computed from the geometry. */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';

import { toScene, type Vec3 } from './coords';
import { mean } from './scene/planar';

export type PresetId = 'overview' | 'street' | 'junction' | 'follow';

export const PRESETS: readonly { readonly id: PresetId; readonly label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'street', label: 'Street level' },
  { id: 'junction', label: 'Junction close-up' },
  { id: 'follow', label: 'Follow ambulance' },
];

export interface Pose {
  readonly position: Vec3;
  readonly target: Vec3;
}

export interface SignalisedJunction {
  readonly id: string;
  readonly name: string;
  readonly centre: XY;
}

/** The junctions with traffic lights, west to east. */
export function signalisedJunctions(geometry: Geometry): SignalisedJunction[] {
  return geometry.tls
    .map((tls) => {
      const area = geometry.junctions.find((j) => j.tls_id === tls.id);
      const points = area?.shape.length ? area.shape.map(xy) : tls.heads.map((h): XY => [h.x, h.y]);
      return { id: tls.id, name: tls.name, centre: mean(points) };
    })
    .sort((a, b) => a.centre[0] - b.centre[0]);
}

/** "Follow" only exists while an ambulance is on the road. */
export function availablePresets(hasAmbulance: boolean): readonly PresetId[] {
  return PRESETS.map((p) => p.id).filter((id) => id !== 'follow' || hasAmbulance);
}

/** The preset to actually use: following nothing falls back to the overview. */
export function resolvePreset(requested: PresetId, hasAmbulance: boolean): PresetId {
  return availablePresets(hasAmbulance).includes(requested) ? requested : 'overview';
}

export function nextJunction(index: number, count: number): number {
  return count > 0 ? (index + 1) % count : 0;
}

/** The whole network in one picture, seen from the south so that north is up, as in 2D. */
export function overviewPose(geometry: Geometry): Pose {
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
  const x = (minX + maxX) / 2;
  const y = (minY + maxY) / 2;
  // far enough for the width and the depth, including the nearer (narrower) southern edge
  const distance = Math.max(220, Math.min(5500, Math.max(maxX - minX, (maxY - minY) * 1.5) * 1.04));
  return {
    position: toScene(x, y - distance * 0.55, distance * 0.7),
    target: toScene(x, y, 0),
  };
}

export function junctionPose(junction: SignalisedJunction): Pose {
  const [x, y] = junction.centre;
  return { position: toScene(x - 42, y - 48, 36), target: toScene(x, y, 1) };
}

/** Eye-height-ish, over the eastbound (northern) lanes west of the first junction, looking east. */
export function streetPose(geometry: Geometry): Pose {
  const first = signalisedJunctions(geometry)[0];
  const [x, y] = first?.centre ?? [0, 0];
  return { position: toScene(x - 70, y + 6, 7), target: toScene(x, y + 2, 1.5) };
}

export const followOffset = (forward: readonly [number, number]): Vec3 => [
  -forward[0] * 26,
  12,
  -forward[1] * 26,
];

/** Camera poses whose line of sight no building may cross. */
export function sightPoses(geometry: Geometry): readonly Pose[] {
  return [
    overviewPose(geometry),
    streetPose(geometry),
    ...signalisedJunctions(geometry).map(junctionPose),
  ];
}
