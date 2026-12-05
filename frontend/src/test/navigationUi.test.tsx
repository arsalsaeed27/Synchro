/** The Places menu, the toolbar and the Locate actions, as a keyboard and mouse user meets them. */
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { vi } from 'vitest';

import { NavigationToolbar } from '@/navigation/NavigationToolbar';
import { PlacesMenu } from '@/navigation/PlacesMenu';
import { buildPlaces } from '@/navigation/places';
import { useNavigation } from '@/navigation/store';

import { FakeSocket } from './fakeSocket';
import { geometry, run, scenario } from './fixtures';
import { raw } from './messages';
import { realGeometry } from './networks';
import { renderApp } from './render';
import { api, server } from './server';

const town = buildPlaces(realGeometry('synchro_town'));
const menuButton = () => screen.getByRole('button', { name: 'Places ▾' });

beforeEach(() => {
  useNavigation.getState().reset();
});

describe('Places menu', () => {
  it('is disabled while the geometry is not loaded', () => {
    render(<NavigationToolbar places={undefined} />);
    expect(menuButton()).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Zoom in' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Back to previous view' })).toBeDisabled();
  });

  it('is walked with the arrows and chosen with Enter', async () => {
    const onSelect = vi.fn();
    const user = userEvent.setup();
    render(<PlacesMenu places={town} onSelect={onSelect} />);
    menuButton().focus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menu', { name: 'Places' })).toBeInTheDocument();
    expect(screen.getAllByRole('menuitem')).toHaveLength(town.length);
    expect(screen.getByRole('menuitem', { name: 'Whole network' })).toHaveFocus();
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: town[2]?.label ?? '' })).toHaveFocus();
    await user.keyboard('{ArrowUp}{Enter}');
    expect(onSelect).toHaveBeenCalledWith(town[1]);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(menuButton()).toHaveFocus();
  });

  it('wraps around, and Escape closes it without choosing', async () => {
    const onSelect = vi.fn();
    const user = userEvent.setup();
    render(<PlacesMenu places={town} onSelect={onSelect} />);
    await user.click(menuButton());
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: town.at(-1)?.label ?? '' })).toHaveFocus();
    await user.keyboard('{Home}{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('shows the places of the network it is given', async () => {
    const user = userEvent.setup();
    const view = render(<PlacesMenu places={town} onSelect={vi.fn()} />);
    view.rerender(
      <PlacesMenu places={buildPlaces(realGeometry('demo_junction'))} onSelect={vi.fn()} />,
    );
    await user.click(menuButton());
    expect(screen.getAllByRole('menuitem').map((i) => i.textContent)).toEqual([
      'Whole network',
      'Demo Junction',
    ]);
  });
});

const stored = (id: number, edge: string, type = 'LANE_CLOSURE') => ({
  id,
  run_id: 11,
  type,
  target_edge_id: edge,
  start_at_sec: 0,
  duration_sec: 300,
  severity: 1,
  lane_index: 0,
  applied_at: 5,
  cleared_at: null,
  rejected_reason: null,
});

describe('on the run page', () => {
  beforeEach(() => {
    FakeSocket.all = [];
    vi.stubGlobal('WebSocket', FakeSocket);
    server.use(
      http.get(api('/networks/2/geometry'), () => HttpResponse.json(geometry)),
      http.get(api('/scenarios/6'), () => HttpResponse.json(scenario)),
      http.get(api('/runs/11'), () => HttpResponse.json({ ...run, status: 'RUNNING' })),
      http.get(api('/runs/11/incidents'), () =>
        HttpResponse.json([
          stored(1, 'eb'),
          stored(2, 'gone'),
          stored(3, 'eb', 'EMERGENCY_VEHICLE'),
        ]),
      ),
    );
  });

  const locate = (name: string) => screen.findByRole('button', { name: `Locate ${name}` });
  const target = () => useNavigation.getState().command?.target;

  it('locates an incident from its row or its button', async () => {
    const { user } = renderApp('/runs/11', 'VIEWER');
    await user.click(await locate('Lane closure on eb'));
    expect(target()).toEqual({ kind: 'incident', id: 1 });
    useNavigation.getState().reset();
    await user.click(screen.getByRole('button', { name: /^Lane closure on eb · active/ }));
    expect(target()).toEqual({ kind: 'incident', id: 1 });
  });

  it('disables Locate where there is nowhere to go', async () => {
    renderApp('/runs/11', 'VIEWER');
    expect(await locate('Lane closure on gone')).toBeDisabled();
    // no ambulance on the road yet
    expect(await locate('Ambulance on eb')).toBeDisabled();
    await waitFor(() => {
      expect(FakeSocket.all.length).toBeGreaterThan(0);
    });
    act(() => {
      FakeSocket.last.send({
        ...raw.snapshot,
        vehicles: [['a', 50, 50, 90, 'ambulance', 9, false]],
      });
    });
    await waitFor(async () => {
      expect(await locate('Ambulance on eb')).toBeEnabled();
    });
  });

  it('sends places, zoom and back to the open view; auto-focus is a 3D matter', async () => {
    const { user } = renderApp('/runs/11', 'VIEWER');
    await screen.findByTestId('map');
    await user.click(menuButton());
    await user.click(screen.getByRole('menuitem', { name: 'Bazaar Chowk' }));
    expect(target()).toMatchObject({ kind: 'place', place: { label: 'Bazaar Chowk' } });
    await user.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(target()).toEqual({ kind: 'zoom', factor: 0.75 });
    act(() => {
      useNavigation.getState().setCanGoBack(true);
    });
    await user.click(screen.getByRole('button', { name: 'Back to previous view' }));
    expect(target()).toEqual({ kind: 'back' });
    expect(screen.queryByLabelText('Auto-focus new incidents')).not.toBeInTheDocument();
  });
});
