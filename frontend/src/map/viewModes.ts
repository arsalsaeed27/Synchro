/**
 * The ways of looking at a live run. The Live Monitor only knows this list, so M5 can add a "3D"
 * entry (same props, same live store) without changing the page.
 */
import type { ComponentType } from 'react';

import type { Geometry } from '@/api/types';

import { TopDownView } from './TopDownView';

export interface ViewProps {
  readonly geometry: Geometry;
  /** Edges with an active incident. */
  readonly incidentEdges: ReadonlySet<string>;
}

export interface ViewMode {
  readonly id: string;
  readonly label: string;
  readonly View: ComponentType<ViewProps>;
}

export const VIEW_MODES: readonly [ViewMode, ...ViewMode[]] = [
  { id: '2d', label: '2D', View: TopDownView },
];
