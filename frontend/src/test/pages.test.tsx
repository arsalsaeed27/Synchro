/** Whole pages against the mock API, the live monitor fed by a hand-driven socket. */
import { act, screen, waitFor, within } from '@testing-library/react';
import { HttpResponse, http } from 'msw';
import { vi } from 'vitest';

import { useLive } from '@/live/store';

import { FakeSocket } from './fakeSocket';
import { geometry, network, run, scenario, summary } from './fixtures';
import { raw } from './messages';
import { renderApp } from './render';
import { api, apiError, page, server } from './server';

const running = { ...run, status: 'RUNNING' as const, summary: null, sim_time_sec: 5 };
const detail = {
  ...network,
  junctions: [{ id: 5, sumo_tls_id: 'J1', name: 'Bazaar Chowk', approaches: [] }],
  road_links: [],
};

beforeEach(() => {
  FakeSocket.all = [];
  vi.stubGlobal('WebSocket', FakeSocket);
  server.use(
    http.get(api('/networks/2/geometry'), () => HttpResponse.json(geometry)),
    http.get(api('/networks/2'), () => HttpResponse.json(detail)),
    http.get(api('/scenarios/6'), () => HttpResponse.json(scenario)),
    http.get(api('/runs/11'), () => HttpResponse.json(running)),
    http.get(api('/runs/11/incidents'), () => HttpResponse.json([])),
    http.get(api('/runs/11/metrics'), () => page([])),
    http.get(api('/runs/11/decisions'), () => page([])),
  );
});

function send(message: unknown) {
  act(() => {
    FakeSocket.last.send(message);
  });
}

async function monitor(role: 'ANALYST' | 'VIEWER' = 'ANALYST') {
  const view = renderApp('/runs/11', role);
  await screen.findByTestId('map');
  await waitFor(() => {
    expect(FakeSocket.all.length).toBeGreaterThan(0);
  });
  return view;
}

describe('live monitor', () => {
  it('opens the stream with the token and shows what arrives', async () => {
    await monitor();
    expect(FakeSocket.last.url).toContain('/ws/runs/11?token=token-1');
    act(() => {
      FakeSocket.last.open();
    });
    send({ ...raw.status, status: 'RUNNING' });
    send(raw.snapshot);
    send(raw.decision);
    send(raw.incident);

    expect(await screen.findByText(/queue 0 veh vs 0 on E–W/)).toBeInTheDocument();
    expect(await screen.findByText('13')).toBeInTheDocument(); // vehicles
    expect(screen.getByText(/E–W · Green 15 s/)).toBeInTheDocument();
    expect(screen.getByText(/Lane closure on eb_j2_u/)).toBeInTheDocument();
    expect(useLive.getState().current?.snapshot.vehicles).toHaveLength(2);
  });

  it('sends pause and stop, and injects an ambulance', async () => {
    const calls: unknown[] = [];
    server.use(
      http.patch(api('/runs/11'), async ({ request }) => {
        calls.push(await request.json());
        return HttpResponse.json(running);
      }),
      http.delete(api('/runs/11'), () => {
        calls.push('stop');
        return HttpResponse.json({ run_id: 11, status: 'RUNNING' }, { status: 202 });
      }),
      http.post(api('/runs/11/incidents'), async ({ request }) => {
        calls.push(await request.json());
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    const { user } = await monitor();
    send({ ...raw.status, status: 'RUNNING' });
    await user.click(screen.getByRole('button', { name: 'Pause' }));
    await user.selectOptions(screen.getByLabelText('Incident type'), 'EMERGENCY_VEHICLE');
    await user.selectOptions(screen.getByLabelText('Road'), 'eb');
    await user.click(screen.getByRole('button', { name: 'Inject' }));
    await user.click(screen.getByRole('button', { name: 'Stop run' }));
    await user.click(screen.getByRole('button', { name: 'Confirm stop' }));

    await waitFor(() => {
      expect(calls).toEqual([
        { paused: true },
        expect.objectContaining({ type: 'EMERGENCY_VEHICLE', target_edge_id: 'eb' }),
        'stop',
      ]);
    });
  });

  it('shows no controls to a VIEWER', async () => {
    await monitor('VIEWER');
    send({ ...raw.status, status: 'RUNNING' });
    expect(screen.queryByRole('button', { name: 'Pause' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Inject' })).not.toBeInTheDocument();
  });

  it('says when the connection is lost, and that a stopped run was stopped', async () => {
    await monitor();
    act(() => {
      FakeSocket.last.drop(1012);
    });
    expect(screen.getByText(/Connection lost. Reconnecting in 1 s/)).toBeInTheDocument();
    send(raw.stopped);
    expect(screen.getByText('Run stopped.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'View results' })).toHaveAttribute(
      'href',
      '/results/11',
    );
  });

  it('closes the socket when the page is left', async () => {
    const { user } = await monitor();
    const socket = FakeSocket.last;
    await user.click(screen.getByRole('link', { name: 'Dashboard' }));
    expect(socket.closedWith).toBe(1000);
  });
});

describe('other pages', () => {
  it('shows a stopped run as Stopped on the results page', async () => {
    server.use(
      http.get(api('/runs/11'), () =>
        HttpResponse.json({
          ...run,
          status: 'FAILED',
          error_message: 'Stopped by user',
          summary: null,
          sim_time_sec: 5,
        }),
      ),
    );
    renderApp('/results/11', 'VIEWER');
    expect(await screen.findByText('Stopped')).toBeInTheDocument();
    expect(screen.getByText(/stopped this run\. It ended at 0:05/)).toBeInTheDocument();
    expect(await screen.findByText('No decisions were recorded.')).toBeInTheDocument();
  });

  it('explains clearly why a run could not start', async () => {
    server.use(
      http.post(api('/runs'), () =>
        apiError(429, 'CapacityExceededError', '4 simulations are already running'),
      ),
    );
    const { user } = renderApp('/runs/new', 'ANALYST');
    await user.click(await screen.findByRole('button', { name: 'Start run' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Too many runs at once');
    expect(alert).toHaveTextContent('4 simulations are already running');
  });

  it('runs a copy when the seed is changed', async () => {
    const calls: unknown[] = [];
    server.use(
      http.post(api('/scenarios'), async ({ request }) => {
        calls.push(await request.json());
        return HttpResponse.json({ ...scenario, id: 99, random_seed: 7 }, { status: 201 });
      }),
      http.post(api('/runs'), async ({ request }) => {
        calls.push(await request.json());
        return HttpResponse.json({ run_id: 11, status: 'QUEUED' }, { status: 202 });
      }),
    );
    const { user, router } = renderApp('/runs/new?scenario=6', 'ANALYST');
    const seed = await screen.findByLabelText('Seed');
    await user.clear(seed);
    await user.type(seed, '7');
    await user.click(screen.getByRole('button', { name: 'Start run' }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/runs/11');
    });
    expect(calls).toMatchObject([{ random_seed: 7 }, { scenario_id: 99, mode: 'ADAPTIVE' }]);
  });

  it('compares two runs with the fixed timer as the base', async () => {
    const fixed = {
      ...run,
      id: 12,
      control_mode: 'FIXED_TIMER',
      summary: { ...summary, avg_waiting_time_sec: 100 },
    };
    server.use(http.get(api('/runs'), () => page([run, fixed])));
    renderApp('/compare?a=11', 'VIEWER');
    const row = (await screen.findByText('Average waiting time (s)', { selector: 'td' })).closest(
      'tr',
    );
    if (!row) throw new Error('no row');
    expect(within(row).getByText('-50.0 % · better')).toHaveClass('text-good-light');
    expect(screen.getByRole('columnheader', { name: 'Fixed timer (run 12)' })).toBeInTheDocument();
    // the adaptive run was picked first, yet the sentence must name the real direction
    expect(
      screen.getByText(/Change is Adaptive \(run 11\) compared with Fixed timer \(run 12\)/),
    ).toBeInTheDocument();
  });

  it('shows the dashboard with the latest results', async () => {
    renderApp('/', 'ANALYST');
    expect(await screen.findByText(/Latest completed run/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Run 11' })).toHaveAttribute('href', '/results/11');
  });
});
