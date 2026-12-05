/** "Take me there": the toolbar and the incident list ask, whichever view is open obeys. */
import { create } from 'zustand';

import { loadAutoFocus, saveAutoFocus } from './autoFocus';
import type { Place } from './places';

export type NavTarget =
  | { readonly kind: 'place'; readonly place: Place }
  | { readonly kind: 'incident'; readonly id: number }
  | { readonly kind: 'back' }
  | { readonly kind: 'zoom'; readonly factor: number };

export interface NavCommand {
  /** Grows with every request, so that asking for the same place twice moves twice. */
  readonly seq: number;
  readonly target: NavTarget;
}

interface Navigation {
  readonly command: NavCommand | null;
  /** The incident the user is looking at: highlighted more strongly. */
  readonly selected: number | null;
  /** The open view has a previous camera to return to. */
  readonly canGoBack: boolean;
  /** Fly to incidents when they start (remembered). */
  readonly autoFocus: boolean;
  setAutoFocus: (on: boolean) => void;
  go: (target: NavTarget) => void;
  setCanGoBack: (can: boolean) => void;
  /** On leaving a view or a run: a new view must not replay old requests. */
  reset: () => void;
}

let seq = 0;

export const useNavigation = create<Navigation>()((set) => ({
  command: null,
  selected: null,
  canGoBack: false,
  autoFocus: loadAutoFocus(),
  setAutoFocus: (autoFocus) => {
    saveAutoFocus(autoFocus);
    set({ autoFocus });
  },
  go: (target) => {
    seq += 1;
    set((state) => ({
      command: { seq, target },
      selected:
        target.kind === 'incident' ? target.id : target.kind === 'zoom' ? state.selected : null,
    }));
  },
  setCanGoBack: (canGoBack) => {
    set({ canGoBack });
  },
  reset: () => {
    set({ command: null, selected: null, canGoBack: false });
  },
}));
