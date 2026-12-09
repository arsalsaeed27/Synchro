import { QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RouterProvider, createMemoryRouter } from 'react-router-dom';

import { FUTURE } from '@/routerFuture';

import { createQueryClient } from '@/api/queryClient';
import { useSession } from '@/api/session';
import { routes } from '@/App';
import { Toaster } from '@/components/Toaster';

import { users, type TestRole } from './fixtures';

/** The whole app at `path`, signed in as `role` (or signed out). */
export function renderApp(path: string, role?: TestRole) {
  if (role) useSession.getState().signIn('token-1', users[role]);
  const router = createMemoryRouter(routes, { initialEntries: [path], future: FUTURE });
  const view = render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} future={{ v7_startTransition: true }} />
      <Toaster />
    </QueryClientProvider>,
  );
  return { ...view, router, user: userEvent.setup() };
}
