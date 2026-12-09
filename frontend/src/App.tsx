import { createBrowserRouter, type RouteObject } from 'react-router-dom';

import { FUTURE } from '@/routerFuture';

import { Layout } from '@/components/Layout';
import { RequireAuth, RequireRole } from '@/components/guards';
import { OPERATORS } from '@/lib/permissions';
import { ComparePage } from '@/pages/ComparePage';
import { DashboardPage } from '@/pages/DashboardPage';
import { LaunchPage } from '@/pages/LaunchPage';
import { LiveMonitorPage } from '@/pages/live/LiveMonitorPage';
import { LoginPage } from '@/pages/LoginPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { ResultsPage } from '@/pages/ResultsPage';
import { RunsPage } from '@/pages/RunsPage';
import { ScenarioEditorPage } from '@/pages/ScenarioEditorPage';
import { ScenariosPage } from '@/pages/ScenariosPage';

export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <Layout />,
        children: [
          { path: '/', element: <DashboardPage /> },
          { path: '/scenarios', element: <ScenariosPage /> },
          { path: '/runs', element: <RunsPage /> },
          { path: '/runs/:id', element: <LiveMonitorPage /> },
          { path: '/results/:runId', element: <ResultsPage /> },
          { path: '/compare', element: <ComparePage /> },
          {
            element: <RequireRole roles={OPERATORS} />,
            children: [
              { path: '/scenarios/new', element: <ScenarioEditorPage /> },
              { path: '/scenarios/:id/edit', element: <ScenarioEditorPage /> },
              { path: '/runs/new', element: <LaunchPage /> },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
];

export const createRouter = () => createBrowserRouter(routes, { future: FUTURE });
