/**
 * The ways of looking at a live run. The Live Monitor only knows this list: every view takes the
 * same props and reads the same live store.
 */
import { lazy, type ComponentType } from 'react';

import type { Geometry, Run } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import { webglUnavailable } from '@/three/webgl';

import { TopDownView } from './TopDownView';

export interface ViewProps {
  readonly geometry: Geometry;
  /** Edges with an active incident. */
  readonly incidentEdges: ReadonlySet<string>;
  /** Every current incident, for views that draw more than the edge. */
  readonly incidents: readonly CurrentIncident[];
  /** Whether the list of incidents has been loaded (before that, none is "new"). */
  readonly incidentsReady: boolean;
  /** Clock time the run began, "HH:MM". */
  readonly startTime: string;
  readonly weather: Run['weather_periods'];
  /** Given to someone who may steer the run: reports what the camera shows. */
  readonly onView?: ((view: { x: number; y: number; radius: number }) => void) | undefined;
  /** A view that stops working says why; the page then falls back to the first view. */
  readonly onUnavailable: (reason: string) => void;
}

export interface ViewMode {
  readonly id: string;
  readonly label: string;
  readonly View: ComponentType<ViewProps>;
  /** Why this view cannot be used on this computer, or null. */
  readonly unavailable?: () => string | null;
}

export const VIEW_MODES: readonly [ViewMode, ...ViewMode[]] = [
  { id: '2d', label: '2D', View: TopDownView },
  {
    id: '3d',
    label: '3D',
    // loaded on first use: Three.js is large
    View: lazy(() => import('@/three/View3D')),
    unavailable: () => webglUnavailable(),
  },
];
