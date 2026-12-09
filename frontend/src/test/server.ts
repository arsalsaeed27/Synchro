/** Mock API (MSW): handlers that behave like the backend for the calls under test. */
import { HttpResponse, http } from 'msw';
import { setupServer } from 'msw/node';

import { network, run, scenario, users, type TestRole } from './fixtures';

export const api = (path: string) => `*/api${path}`;

export const apiError = (status: number, error: string, message: string) =>
  HttpResponse.json({ error, message }, { status });

export const page = (items: readonly object[], total = items.length) =>
  HttpResponse.json({ items, total, limit: 50, offset: 0 });

export const handlers = [
  http.post(api('/auth/login'), async ({ request }) => {
    const body = (await request.json()) as { username: string; password: string };
    if (body.password !== 'right-password') {
      return apiError(401, 'AuthError', 'Wrong username or password');
    }
    const role = (body.username.toUpperCase() as TestRole) in users ? body.username : 'analyst';
    return HttpResponse.json({
      access_token: 'token-1',
      token_type: 'bearer',
      expires_in: 3600,
      user: users[role.toUpperCase() as TestRole],
    });
  }),
  http.get(api('/networks'), () => page([network])),
  http.get(api('/scenarios'), () => page([scenario])),
  http.get(api('/runs/:id/incidents'), () => HttpResponse.json([])),
  http.get(api('/runs/options'), () => HttpResponse.json({ incidents_per_hour: 55 })),
  http.get(api('/runs'), () => page([run])),
];

export const server = setupServer(...handlers);
