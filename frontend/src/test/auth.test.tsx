import { screen, waitFor } from '@testing-library/react';
import { HttpResponse, http } from 'msw';

import { request } from '@/api/client';
import {
  ConflictError,
  ForbiddenError,
  NetworkError,
  NotFoundError,
  RateLimitedError,
  UnauthorizedError,
  ValidationError,
  toApiError,
} from '@/api/errors';
import { useSession } from '@/api/session';

import { users } from './fixtures';
import { renderApp } from './render';
import { api, apiError, server } from './server';

describe('signing in', () => {
  it('shows a card with the logo and the Sign in button, and no figures', async () => {
    renderApp('/login');
    await screen.findByRole('heading', { name: 'Sign in' });
    expect(screen.getByRole('img', { name: 'SYNCHRO logo' })).toHaveAttribute(
      'src',
      '/synchro-logo.svg',
    );
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled();
    expect(screen.queryByText(/demo accounts|admin|viewer|env\.example/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/average wait|queue|throughput/i)).not.toBeInTheDocument();
  });

  it('redirects a visitor to the login page and back after signing in', async () => {
    const { user, router } = renderApp('/scenarios');
    await screen.findByRole('heading', { name: 'Sign in' });
    await user.type(screen.getByLabelText('Username'), 'analyst');
    await user.type(screen.getByLabelText('Password'), 'right-password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    await screen.findByRole('heading', { name: 'Scenarios' });
    expect(router.state.location.pathname).toBe('/scenarios');
    expect(useSession.getState().token).toBe('token-1');
    expect(sessionStorage.getItem('synchro.session')).toContain('token-1');
  });

  it('shows one message for a wrong password and stays signed out', async () => {
    const { user } = renderApp('/login');
    await user.type(screen.getByLabelText('Username'), 'analyst');
    await user.type(screen.getByLabelText('Password'), 'nope');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.');
    expect(useSession.getState().token).toBeNull();
  });

  it('ends the session and shows the login page when the API answers 401', async () => {
    server.use(http.get(api('/runs'), () => apiError(401, 'AuthError', 'Token expired')));
    renderApp('/runs', 'ANALYST');

    await screen.findByRole('heading', { name: 'Sign in' });
    expect(useSession.getState().token).toBeNull();
    expect(sessionStorage.getItem('synchro.session')).toBeNull();
  });

  it('sends the token and forgets it on sign out', async () => {
    let sent: string | null = null;
    server.use(
      http.get(api('/runs'), ({ request: r }) => {
        sent = r.headers.get('Authorization');
        return HttpResponse.json({ items: [], total: 0, limit: 15, offset: 0 });
      }),
    );
    const { user } = renderApp('/runs', 'VIEWER');
    await waitFor(() => {
      expect(sent).toBe('Bearer token-1');
    });
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByRole('heading', { name: 'Sign in' });
  });
});

describe('API errors', () => {
  it.each([
    [401, UnauthorizedError],
    [403, ForbiddenError],
    [404, NotFoundError],
    [409, ConflictError],
    [422, ValidationError],
    [429, RateLimitedError],
  ])('turns %i into its own class', (status, Kind) => {
    const error = toApiError(status, { error: 'X', message: 'why', run_id: 4 });
    expect(error).toBeInstanceOf(Kind);
    expect(error).toMatchObject({ message: 'why', code: 'X', status, runId: 4 });
  });

  it('copes with a body that is not the documented shape', () => {
    expect(toApiError(500, '<html>').message).toBe('The server answered 500');
  });

  it('reports an unreachable server as NetworkError', async () => {
    server.use(http.get(api('/runs'), () => HttpResponse.error()));
    await expect(request('/runs')).rejects.toBeInstanceOf(NetworkError);
  });

  it('does not sign out on a 403', async () => {
    useSession.getState().signIn('token-1', users.VIEWER);
    server.use(http.get(api('/runs'), () => apiError(403, 'PermissionDeniedError', 'no')));
    await expect(request('/runs')).rejects.toBeInstanceOf(ForbiddenError);
    expect(useSession.getState().token).toBe('token-1');
  });
});
