/** Switching between 2D and 3D on a live run, and falling back to 2D. */
import { act, screen, waitFor } from '@testing-library/react';
import { HttpResponse, http } from 'msw';
import { vi } from 'vitest';

import { useLive } from '@/live/store';
import type { ViewProps } from '@/map/viewModes';
import { CONTEXT_LOST, NO_WEBGL } from '@/three/webgl';

import { FakeSocket } from './fakeSocket';
import { geometry, run, scenario } from './fixtures';
import { raw } from './messages';
import { renderApp } from './render';
import { api, server } from './server';

// the real view needs a GPU; this one only shows that the page mounted it and can be told to stop
vi.mock('@/three/View3D', () => ({
  default: ({ onUnavailable }: ViewProps) => (
    <button
      type="button"
      data-testid="three"
      onClick={() => {
        onUnavailable(CONTEXT_LOST);
      }}
    >
      lose the context
    </button>
  ),
}));

const running = { ...run, status: 'RUNNING' as const, summary: null };

beforeEach(() => {
  FakeSocket.all = [];
  vi.stubGlobal('WebSocket', FakeSocket);
  server.use(
    http.get(api('/networks/2/geometry'), () => HttpResponse.json(geometry)),
    http.get(api('/scenarios/6'), () => HttpResponse.json(scenario)),
    http.get(api('/runs/11'), () => HttpResponse.json(running)),
    http.get(api('/runs/11/incidents'), () => HttpResponse.json([])),
  );
});

afterEach(() => {
  vi.restoreAllMocks();
});

async function open(webgl: boolean) {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue((webgl ? {} : null) as never);
  const view = renderApp('/runs/11', 'ANALYST');
  await screen.findByTestId('map');
  await waitFor(() => {
    expect(FakeSocket.all.length).toBeGreaterThan(0);
  });
  act(() => {
    FakeSocket.last.send({ ...raw.status, status: 'RUNNING' });
    FakeSocket.last.send(raw.snapshot);
  });
  return view;
}

describe('2D and 3D', () => {
  it('switches both ways without touching the run or its WebSocket', async () => {
    const { user } = await open(true);
    const sockets = FakeSocket.all.length;
    const socket = FakeSocket.last;
    await user.click(screen.getByRole('button', { name: '3D' }));
    expect(await screen.findByTestId('three')).toBeInTheDocument();
    expect(screen.queryByTestId('map')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '2D' }));
    expect(await screen.findByTestId('map')).toBeInTheDocument();

    expect(FakeSocket.all).toHaveLength(sockets);
    expect(socket.closedWith).toBeUndefined();
    expect(useLive.getState().current?.snapshot.t).toBe(15); // the live data is still there
  });

  it('stays in 2D with a clear message when WebGL is unavailable', async () => {
    const { user } = await open(false);
    await user.click(screen.getByRole('button', { name: '3D' }));
    expect(screen.getByRole('alert')).toHaveTextContent(NO_WEBGL);
    expect(screen.getByTestId('map')).toBeInTheDocument();
  });

  it('returns to 2D when the graphics context is lost', async () => {
    const { user } = await open(true);
    await user.click(screen.getByRole('button', { name: '3D' }));
    await user.click(await screen.findByTestId('three'));
    expect(await screen.findByTestId('map')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(CONTEXT_LOST);
  });
});
