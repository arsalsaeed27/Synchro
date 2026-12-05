/** Turn metric rows into chart series. */
import type { MetricRow } from '@/api/types';

export type SeriesPoint = Readonly<Record<string, number>>;

/** One point per sample time with a column per junction id. */
export function byTime(
  rows: readonly MetricRow[],
  value: (row: MetricRow) => number,
): readonly SeriesPoint[] {
  const points = new Map<number, Record<string, number>>();
  for (const row of rows) {
    const point = points.get(row.sim_time_sec) ?? { t: row.sim_time_sec };
    point[String(row.junction_id)] = value(row);
    points.set(row.sim_time_sec, point);
  }
  return [...points.values()].sort((a, b) => (a.t ?? 0) - (b.t ?? 0));
}
