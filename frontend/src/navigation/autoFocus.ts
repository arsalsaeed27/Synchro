/** Whether to fly to a newly started incident, and the user's choice about it. */
import type { CurrentIncident } from '@/live/incidents';

export const AUTO_FOCUS_KEY = 'synchro.autoFocus';

type Store = Pick<Storage, 'getItem' | 'setItem'>;
const browserStore = (): Store => window.localStorage;

/** On unless the user turned it off. */
export function loadAutoFocus(store: () => Store = browserStore): boolean {
  try {
    return store().getItem(AUTO_FOCUS_KEY) !== 'off';
  } catch {
    return true;
  }
}

export function saveAutoFocus(on: boolean, store: () => Store = browserStore): void {
  try {
    store().setItem(AUTO_FOCUS_KEY, on ? 'on' : 'off');
  } catch {
    // the choice then lasts until the page is reloaded
  }
}

export interface FocusInput {
  /** Ids already dealt with; null until the first list of incidents has arrived. */
  readonly seen: ReadonlySet<number> | null;
  readonly incidents: readonly CurrentIncident[];
  readonly enabled: boolean;
  /** The user is holding the camera. */
  readonly dragging: boolean;
  /** Whether there is a place to go to yet (an ambulance may not have appeared). */
  readonly locatable: (incident: CurrentIncident) => boolean;
}

export interface FocusDecision {
  readonly seen: ReadonlySet<number>;
  readonly focus: number | null;
}

/**
 * Each incident is offered once, when it first becomes active and has a location. Incidents that
 * were already running when the view opened are not "new". If the toggle is off or the user is
 * dragging, the incident counts as offered: the camera is not moved later behind their back.
 */
export function decideFocus(input: FocusInput): FocusDecision {
  const { seen, incidents, enabled, dragging, locatable } = input;
  const active = incidents.filter((i) => i.state === 'active');
  if (seen === null) return { seen: new Set(active.map((i) => i.id)), focus: null };
  const fresh = active.filter((i) => !seen.has(i.id) && locatable(i));
  if (fresh.length === 0) return { seen, focus: null };
  const next = new Set([...seen, ...fresh.map((i) => i.id)]);
  const newest = fresh.at(-1);
  return { seen: next, focus: enabled && !dragging && newest ? newest.id : null };
}
