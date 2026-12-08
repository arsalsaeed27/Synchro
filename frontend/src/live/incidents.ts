/** Merge the stored incidents (REST) with what the stream has said since. */
import type { Incident } from '@/api/types';

import type { LiveIncident } from './state';

/** Weather is a scenario setting, never listed as an incident (old runs may still hold rows). */
export const isWeather = (type: string): boolean =>
  type === 'RAIN' || type === 'LOCAL_RAIN' || type === 'SMOG';

export interface CurrentIncident {
  readonly id: number;
  readonly type: string;
  readonly edge: string;
  /** "pending": accepted or scheduled but not yet applied by the simulation. */
  readonly state: 'active' | 'pending';
  /** From the stored row: the closed lane, and the surge multiplier or speed limit. */
  readonly lane?: number | null | undefined;
  readonly severity?: number | undefined;
}

/**
 * The incidents in effect right now; ones not yet applied are never returned. The stream is newer
 * than the database.
 */
export function currentIncidents(
  stored: readonly Incident[],
  live: Readonly<Record<number, LiveIncident>>,
): readonly CurrentIncident[] {
  const result = new Map<number, CurrentIncident>();
  for (const row of stored) {
    if (row.cleared_at !== null || row.rejected_reason !== null) continue;
    result.set(row.id, {
      id: row.id,
      type: row.type,
      edge: row.target_edge_id,
      state: row.applied_at === null ? 'pending' : 'active',
      lane: row.lane_index,
      severity: row.severity,
    });
  }
  for (const event of Object.values(live)) {
    if (event.state !== 'applied') {
      result.delete(event.id);
      continue;
    }
    const known = result.get(event.id);
    result.set(event.id, {
      id: event.id,
      type: event.type ?? known?.type ?? 'INCIDENT',
      edge: event.edge ?? known?.edge ?? '',
      state: 'active',
      lane: known?.lane,
      severity: known?.severity,
    });
  }
  // filtered last: a scheduled row still supplies the lane and severity once it starts
  return [...result.values()]
    .filter((i) => i.state === 'active' && !isWeather(i.type))
    .sort((a, b) => a.id - b.id);
}
