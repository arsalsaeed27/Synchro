/** Zustand holder of the live run. The canvas reads it directly in its animation frame. */
import { create } from 'zustand';

import type { StreamMessage } from './messages';
import { reduce } from './reducer';
import { initialLiveState, type LiveState } from './state';

export type Connection = 'connecting' | 'open' | 'reconnecting' | 'ended' | 'refused';

interface LiveStore extends LiveState {
  readonly connection: Connection;
  readonly note: string;
  /** Messages the parser refused (shown for diagnosis). */
  readonly rejected: number;
  apply: (message: StreamMessage, now: number) => void;
  setConnection: (connection: Connection, note?: string) => void;
  countRejected: () => void;
  reset: () => void;
}

const fresh = { ...initialLiveState, connection: 'connecting' as const, note: '', rejected: 0 };

export const useLive = create<LiveStore>()((set) => ({
  ...fresh,
  apply: (message, now) => {
    set((state) => reduce(state, message, now));
  },
  setConnection: (connection, note = '') => {
    set({ connection, note });
  },
  countRejected: () => {
    set((state) => ({ rejected: state.rejected + 1 }));
  },
  reset: () => {
    set(fresh);
  },
}));
