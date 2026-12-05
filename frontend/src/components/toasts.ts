import { create } from 'zustand';

export interface Toast {
  readonly id: number;
  readonly kind: 'error' | 'success';
  readonly text: string;
}

interface Toasts {
  readonly toasts: readonly Toast[];
  push: (kind: Toast['kind'], text: string) => void;
  dismiss: (id: number) => void;
}

const LIFETIME_MS = 6000;
let nextId = 1;

export const useToasts = create<Toasts>()((set, get) => ({
  toasts: [],
  push: (kind, text) => {
    const id = nextId++;
    set({ toasts: [...get().toasts.slice(-3), { id, kind, text }] });
    setTimeout(() => {
      get().dismiss(id);
    }, LIFETIME_MS);
  },
  dismiss: (id) => {
    set({ toasts: get().toasts.filter((t) => t.id !== id) });
  },
}));

export const toast = {
  error: (text: string) => {
    useToasts.getState().push('error', text);
  },
  success: (text: string) => {
    useToasts.getState().push('success', text);
  },
};
