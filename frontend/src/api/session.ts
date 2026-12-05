/** The signed-in session: held in memory, restored from sessionStorage after a reload. */
import { create } from 'zustand';

import type { User } from './types';

const KEY = 'synchro.session';

interface Session {
  readonly token: string | null;
  readonly user: User | null;
  signIn: (token: string, user: User) => void;
  signOut: () => void;
}

function restore(): Pick<Session, 'token' | 'user'> {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (raw) {
      const saved = JSON.parse(raw) as { token?: unknown; user?: unknown };
      if (typeof saved.token === 'string' && typeof saved.user === 'object' && saved.user) {
        return { token: saved.token, user: saved.user as User };
      }
    }
  } catch {
    // unreadable or blocked storage: start signed out
  }
  return { token: null, user: null };
}

export const useSession = create<Session>()((set) => ({
  ...restore(),
  signIn: (token, user) => {
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ token, user }));
    } catch {
      // the session then lasts until the page is reloaded
    }
    set({ token, user });
  },
  signOut: () => {
    try {
      sessionStorage.removeItem(KEY);
    } catch {
      // nothing was stored
    }
    set({ token: null, user: null });
  },
}));
