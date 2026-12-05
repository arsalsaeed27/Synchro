/** Compare two completed runs. Same formula as the backend (value_objects.percent_change). */
import type { Run, Summary } from '@/api/types';

export interface CompareMetric {
  readonly key: keyof Summary;
  readonly label: string;
  readonly lowerIsBetter: boolean;
}

export const COMPARE_METRICS: readonly CompareMetric[] = [
  { key: 'avg_waiting_time_sec', label: 'Average waiting time (s)', lowerIsBetter: true },
  { key: 'avg_queue_length', label: 'Average queue (veh)', lowerIsBetter: true },
  { key: 'max_queue_length', label: 'Longest queue (veh)', lowerIsBetter: true },
  { key: 'avg_travel_time_sec', label: 'Average travel time (s)', lowerIsBetter: true },
  { key: 'throughput_veh', label: 'Throughput (veh/h)', lowerIsBetter: false },
  { key: 'vehicles_completed', label: 'Vehicles completed', lowerIsBetter: false },
];

/** (value − base) / base × 100; 0 when both are 0; null when only the base is 0. */
export function changePct(value: number, base: number): number | null {
  if (base === 0) return value === 0 ? 0 : null;
  return Math.round(((value - base) / base) * 10000) / 100;
}

export type Verdict = 'better' | 'worse' | 'same' | 'unknown';

export function verdict(value: number, base: number, lowerIsBetter: boolean): Verdict {
  if (value === base) return 'same';
  return value < base === lowerIsBetter ? 'better' : 'worse';
}

export interface CompareRow {
  readonly metric: CompareMetric;
  readonly base: number;
  readonly value: number;
  readonly change: number | null;
  readonly verdict: Verdict;
}

export function compareSummaries(base: Summary, value: Summary): readonly CompareRow[] {
  return COMPARE_METRICS.map((metric) => ({
    metric,
    base: base[metric.key],
    value: value[metric.key],
    change: changePct(value[metric.key], base[metric.key]),
    verdict: verdict(value[metric.key], base[metric.key], metric.lowerIsBetter),
  }));
}

export const isCompleted = (run: Run): boolean =>
  run.status === 'COMPLETED' && run.summary !== null;

/**
 * Two runs are comparable when they ran the same scenario (which fixes the network, demand,
 * duration and seed).
 */
export const comparable = (a: Run, b: Run): boolean =>
  a.id !== b.id && a.scenario_id === b.scenario_id && isCompleted(a) && isCompleted(b);

export const formatChange = (change: number | null): string =>
  change === null ? 'n/a' : `${change > 0 ? '+' : ''}${change.toFixed(1)} %`;
