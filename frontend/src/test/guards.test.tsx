import { screen } from '@testing-library/react';

import { renderApp } from './render';

describe('role guard', () => {
  it.each(['/scenarios/new', '/runs/new', '/scenarios/6/edit'])(
    'shows a VIEWER the 403 page at %s',
    async (path) => {
      renderApp(path, 'VIEWER');
      expect(await screen.findByRole('heading', { name: /403/ })).toBeInTheDocument();
    },
  );

  it('hides what a VIEWER cannot use', async () => {
    renderApp('/scenarios', 'VIEWER');
    await screen.findByText('Rush hour (synchro_town)');
    expect(screen.queryByRole('link', { name: 'Start a run' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'New scenario' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
  });

  it.each(['ADMIN', 'ANALYST'] as const)('offers them to %s', async (role) => {
    renderApp('/scenarios', role);
    await screen.findByText('Rush hour (synchro_town)');
    expect(screen.getByRole('link', { name: 'Start a run' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'New scenario' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Delete' })).toBeInTheDocument();
  });

  it('has a 404 page', async () => {
    renderApp('/nowhere', 'ANALYST');
    expect(await screen.findByRole('heading', { name: /404/ })).toBeInTheDocument();
  });
});
