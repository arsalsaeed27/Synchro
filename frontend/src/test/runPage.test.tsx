/** The run page's scenario line, the full-screen button and which incidents are shown. */
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { createRef } from 'react';
import { vi } from 'vitest';

import { ScenarioLine } from '@/pages/live/ScenarioLine';
import { FullscreenButton } from '@/three/Fullscreen';
import { useFullscreen } from '@/three/useFullscreen';

import { FakeSocket } from './fakeSocket';
import { geometry, run, scenario } from './fixtures';
import { renderApp } from './render';
import { api, server } from './server';

function serveRunPage(incidents: unknown[]) {
  FakeSocket.all = [];
  vi.stubGlobal('WebSocket', FakeSocket);
  server.use(
    http.get(api('/networks/2/geometry'), () => HttpResponse.json(geometry)),
    http.get(api('/scenarios/6'), () => HttpResponse.json(scenario)),
    http.get(api('/runs/11'), () => HttpResponse.json({ ...run, status: 'RUNNING' })),
    http.get(api('/runs/11/incidents'), () => HttpResponse.json(incidents)),
  );
}

describe('run page', () => {
  it('names the scenario and the map, and never shows a blank part', async () => {
    serveRunPage([]);
    renderApp('/runs/11', 'VIEWER');
    expect(
      await screen.findByText(
        `Scenario: ${run.scenario_name} (${run.network_name}) · 08:00 to 09:00`,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Weather: Clear')).toBeInTheDocument();

    const part = render(<ScenarioLine scenario="Morning peak" map={undefined} />);
    expect(part.container).toHaveTextContent(/^Scenario: Morning peak$/);
    part.rerender(<ScenarioLine scenario="" map="synchro_town" />);
    expect(part.container).toHaveTextContent(/^Map: synchro_town$/);
    part.rerender(<ScenarioLine scenario={null} map={null} />);
    expect(part.container).toBeEmptyDOMElement();
  });

  it('shows no pending incident and says so', async () => {
    serveRunPage([
      {
        id: 4,
        run_id: 11,
        type: 'BREAKDOWN',
        target_edge_id: 'eb',
        start_at_sec: 500,
        duration_sec: 60,
        severity: 1,
        lane_index: 0,
        applied_at: null,
        cleared_at: null,
        rejected_reason: null,
        automatic: true,
      },
    ]);
    renderApp('/runs/11', 'VIEWER');
    expect(await screen.findByText('No active incident')).toBeInTheDocument();
    expect(screen.queryByText(/Breakdown on/)).not.toBeInTheDocument();
    expect(screen.queryByText(/pending/)).not.toBeInTheDocument();
  });
});

describe('full screen', () => {
  const target = createRef<HTMLDivElement>();
  function View() {
    const screenState = useFullscreen(target);
    return (
      <div ref={target}>
        <FullscreenButton {...screenState} />
      </div>
    );
  }
  const nowShowing = (element: Element | null) => {
    Object.defineProperty(document, 'fullscreenElement', { configurable: true, value: element });
    act(() => {
      document.dispatchEvent(new Event('fullscreenchange'));
    });
  };

  it('is an icon with a tooltip that changes with the state', () => {
    const view = render(<FullscreenButton full={false} toggle={() => undefined} />);
    const button = screen.getByRole('button', { name: 'Full screen' });
    expect(button).toHaveTextContent(/^$/);
    expect(button).toHaveAttribute('title', 'Full screen');
    expect(button.querySelector('svg')).toHaveAttribute('data-icon', 'outward');
    view.rerender(<FullscreenButton full toggle={() => undefined} />);
    expect(button).toHaveAccessibleName('Exit full screen');
    expect(button).toHaveAttribute('title', 'Exit full screen');
    expect(button).toHaveTextContent(/^$/);
    expect(button.querySelector('svg')).toHaveAttribute('data-icon', 'inward');
  });

  it('toggles its label, follows Esc and ignores a refusal', async () => {
    const user = userEvent.setup();
    render(<View />);
    const element = target.current as HTMLDivElement;
    element.requestFullscreen = vi.fn().mockRejectedValueOnce(new Error('refused'));
    await user.click(screen.getByRole('button', { name: 'Full screen' }));
    expect(screen.getByRole('button', { name: 'Full screen' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Full screen' }));
    nowShowing(element);
    const exit = vi.fn().mockResolvedValue(undefined);
    document.exitFullscreen = exit;
    await user.click(screen.getByRole('button', { name: 'Exit full screen' }));
    expect(exit).toHaveBeenCalled();
    nowShowing(null); // the same event Esc produces
    expect(screen.getByRole('button', { name: 'Full screen' })).toBeInTheDocument();
  });
});
