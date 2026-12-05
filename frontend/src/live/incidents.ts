/** Merge the stored incidents (REST) with what the stream has said since. */
import type { Incident } from '@/api/types';

import type { LiveIncident } from './state';

export interface CurrentIncident {
  readonly id: number;
  readonly type: string;
  readonly edge: string;
  /** "pending": accepted or scheduled but not yet applied by the simulation. */
  readonly state: 'active' | 'pending';
}

/** Incidents that are neither cleared nor rejected. The stream is newer than the database. */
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
    });
  }
  return [...result.values()].sort((a, b) => a.id - b.id);
}
