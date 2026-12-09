import { fireEvent, screen, waitFor } from '@testing-library/react';
import { HttpResponse, http } from 'msw';

import { geometry, scenario } from './fixtures';
import { renderApp } from './render';
import { api, apiError, server } from './server';

beforeEach(() => {
  server.use(http.get(api('/networks/2/geometry'), () => HttpResponse.json(geometry)));
});

describe('scenario form', () => {
  it('shows the running total and blocks saving until the mix is 100 %', async () => {
    renderApp('/scenarios/new', 'ANALYST');
    const car = await screen.findByRole('slider', { name: /car/i });
    expect(screen.getByText('Total: 100 %')).toBeInTheDocument();

    fireEvent.change(car, { target: { value: '70' } });
    expect(screen.getByText('Total: 115 %')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save scenario' })).toBeDisabled();

    fireEvent.change(car, { target: { value: '55' } });
    expect(screen.getByRole('button', { name: 'Save scenario' })).toBeEnabled();
  });

  it('marks wrong fields and sends nothing', async () => {
    const { user } = renderApp('/scenarios/new', 'ANALYST');
    const duration = await screen.findByLabelText('Duration (s)');
    await user.clear(duration);
    await user.type(duration, '30');
    await user.click(screen.getByRole('button', { name: 'Save scenario' }));

    expect(duration).toHaveAttribute('aria-invalid', 'true');
    expect(duration).toHaveAccessibleDescription('Whole seconds from 60 to 7200.');
    expect(screen.getByText('Choose a network.')).toBeInTheDocument();
  });

  it('creates a scenario with an incident', async () => {
    let sent: unknown;
    server.use(
      http.post(api('/scenarios'), async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(scenario, { status: 201 });
      }),
    );
    const { user, router } = renderApp('/scenarios/new', 'ANALYST');
    await user.type(await screen.findByLabelText('Name'), 'Evening');
    await user.click(screen.getByRole('radio', { name: 'synchro_town' }));
    await user.click(screen.getByRole('button', { name: 'Add incident' }));
    await user.selectOptions(screen.getByLabelText('Incident type'), 'ROAD_WORKS');
    await screen.findByRole('option', { name: 'Main Boulevard, eastbound' });
    await user.selectOptions(screen.getByLabelText('Road'), 'eb');
    await user.selectOptions(screen.getByLabelText('Lane'), '0');
    await user.click(screen.getByRole('button', { name: 'Save scenario' }));

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/scenarios');
    });
    expect(sent).toMatchObject({
      name: 'Evening',
      incidents: [{ type: 'ROAD_WORKS', target_edge_id: 'eb', duration_sec: 600, severity: 60 }],
    });
  });

  it('shows the server message when the scenario can no longer change', async () => {
    server.use(
      http.get(api('/scenarios/6'), () => HttpResponse.json(scenario)),
      http.patch(api('/scenarios/6'), () =>
        apiError(409, 'ConflictError', 'Scenario 6 has simulation runs and is kept for them'),
      ),
    );
    const { user } = renderApp('/scenarios/6/edit', 'ANALYST');
    await user.click(await screen.findByRole('button', { name: 'Save scenario' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('has simulation runs');
  });
});
