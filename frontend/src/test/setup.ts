import '@testing-library/jest-dom/vitest';

import { cleanup, configure } from '@testing-library/react';
import { createElement } from 'react';
import { afterAll, afterEach, beforeAll, vi } from 'vitest';

import { useSession } from '@/api/session';
import { useToasts } from '@/components/toasts';

import { server } from './server';

// Konva needs a real canvas, which jsdom does not have. The drawing itself is tested through its
// pure parts (map.test.ts); how it looks is checked by eye.
vi.mock('@/map/TopDownView', () => ({
  TopDownView: () => createElement('div', { 'data-testid': 'map' }),
}));

// React Router builds a `Request` on every navigation. Here that is Node's Request, which refuses
// jsdom's AbortSignal, so navigation would silently fail. Browsers have one AbortSignal; drop it.
const NodeRequest = globalThis.Request;
vi.stubGlobal(
  'Request',
  class extends NodeRequest {
    constructor(input: RequestInfo | URL, init: RequestInit = {}) {
      const rest = { ...init };
      delete rest.signal;
      super(input, rest);
    }
  },
);

// jsdom has no layout engine; Recharts only needs the observer to exist
vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

beforeAll(() => {
  // a request without a handler is a test mistake, not something to ignore
  server.listen({ onUnhandledRequest: 'error' });
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  useSession.getState().signOut();
  useToasts.setState({ toasts: [] });
});

afterAll(() => {
  server.close();
});

// jsdom has no canvas: say so quietly instead of printing "Not implemented" for every check
HTMLCanvasElement.prototype.getContext = () =>
  null;

// the 3D view loads lazily, which takes longer when many test files run at once
configure({ asyncUtilTimeout: 6000 });
