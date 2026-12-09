/** Where it is raining or smoggy right now. Pure: positions in SUMO metres. */
import type { Geometry, Run } from '@/api/types';
import type { XY } from '@/map/geometry';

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

/** The weather in force `seconds` into the run. */
export function weatherAreas(
  geometry: Geometry,
  periods: Run['weather_periods'],
  seconds: number,
): WeatherArea[] {
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
  return periods.flatMap((period, id): WeatherArea[] => {
    if (seconds < period.start_sec || seconds >= period.end_sec) return [];
    const kind = period.kind === 'SMOG' ? 'smog' : 'rain';
    if (period.radius_m === null) {
      // everywhere: a circle that covers the whole network
      const centre: XY = [(minX + maxX) / 2, (minY + maxY) / 2];
      return [{ id, kind, centre, radius: Math.hypot(maxX - minX, maxY - minY) / 2 }];
    }
    const lane = geometry.lanes.find((l) => l.edge === period.edge);
    return lane ? [{ id, kind, centre: midpoint(lane.shape), radius: period.radius_m }] : [];
  });
}
