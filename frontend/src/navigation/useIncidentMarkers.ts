/** The active incidents as things to mark on a view: fixed places, and those that move. */
import { useMemo } from 'react';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';

import { locateIncident, type IncidentLocation } from './incidentLocation';

export interface IncidentMarkers {
  readonly fixed: readonly IncidentLocation[];
  /** Ids of ambulance incidents: their marker goes where the ambulance is, frame by frame. */
  readonly moving: readonly number[];
}

export function incidentMarkers(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
): IncidentMarkers {
  const fixed = incidents.flatMap((i) => {
    const location = locateIncident(geometry, i, null);
    return location ? [location] : [];
  });
  const moving = incidents
    .filter((i) => i.state === 'active' && i.type === 'EMERGENCY_VEHICLE')
    .map((i) => i.id);
  return { fixed, moving };
}

export function useIncidentMarkers(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
): IncidentMarkers {
  // the page builds a new array on every render: recompute only when the content changes
  const key = JSON.stringify(incidents);
  return useMemo(
    () => incidentMarkers(geometry, JSON.parse(key) as CurrentIncident[]),
    [geometry, key],
  );
}
