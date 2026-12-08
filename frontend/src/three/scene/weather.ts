/** Where it is raining or smoggy right now. Pure: positions in SUMO metres. */
import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import type { XY } from '@/map/geometry';

export const DEFAULT_RADIUS_M = 80;

export interface WeatherArea {
  readonly id: number;
  readonly kind: 'rain' | 'smog';
  readonly centre: XY;
  readonly radius: number;
}

/** Half way along a polyline: where the backend centres local weather. */
export function midpoint(shape: readonly (readonly number[])[]): XY {
  const points = shape.map((p): XY => [p[0] ?? 0, p[1] ?? 0]);
  const steps = points.slice(1).map((b, i) => {
    const a = points[i] ?? b;
    return Math.hypot(b[0] - a[0], b[1] - a[1]);
  });
  let left = steps.reduce((sum, s) => sum + s, 0) / 2;
  for (const [i, step] of steps.entries()) {
    const a = points[i];
    const b = points[i + 1];
    if (a && b && step > 0 && left <= step) {
      const k = left / step;
      return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
    }
    left -= step;
  }
  return points[0] ?? [0, 0];
}

export function weatherAreas(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
): WeatherArea[] {
  const areas: WeatherArea[] = [];
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
  for (const incident of incidents) {
    if (incident.state !== 'active') continue;
    if (incident.type === 'RAIN') {
      // everywhere: a circle that covers the whole network
      areas.push({
        id: incident.id,
        kind: 'rain',
        centre: [(minX + maxX) / 2, (minY + maxY) / 2],
        radius: Math.hypot(maxX - minX, maxY - minY) / 2,
      });
    } else if (incident.type === 'LOCAL_RAIN' || incident.type === 'SMOG') {
      const lane = geometry.lanes.find((l) => l.edge === incident.edge);
      if (!lane) continue;
      const severity = incident.severity ?? 0;
      areas.push({
        id: incident.id,
        kind: incident.type === 'SMOG' ? 'smog' : 'rain',
        centre: midpoint(lane.shape),
        radius: severity > 1 ? severity : DEFAULT_RADIUS_M,
      });
    }
  }
  return areas;
}
