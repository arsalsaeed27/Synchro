import { useQueryClient } from '@tanstack/react-query';
import { NavLink, Outlet, useLocation } from 'react-router-dom';

import { useSession } from '@/api/session';
import { canOperate } from '@/lib/permissions';

import { ErrorBoundary } from './ErrorBoundary';

const LINKS = [
  { to: '/', label: 'Dashboard', operatorsOnly: false },
  { to: '/scenarios', label: 'Scenarios', operatorsOnly: false },
  { to: '/runs/new', label: 'Start a run', operatorsOnly: true },
  { to: '/runs', label: 'Run history', operatorsOnly: false },
  { to: '/compare', label: 'Compare', operatorsOnly: false },
] as const;

export function Layout() {
  const { user, signOut } = useSession();
  const client = useQueryClient();
  const location = useLocation();

  return (
    <div className="flex min-h-full flex-col">
      <header className="flex flex-wrap items-center gap-4 border-b border-border bg-header px-4 py-2">
        <span className="flex items-center gap-2">
          <img src="/synchro-logo.svg" alt="" width={32} height={32} />
          <span className="font-heading text-xl font-bold text-accent">SYNCHRO</span>
        </span>
        <nav aria-label="Main" className="flex flex-wrap gap-1">
          {LINKS.filter((link) => !link.operatorsOnly || canOperate(user?.role)).map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end
              className={({ isActive }) =>
                `flex min-h-touch items-center rounded px-3 ${
                  isActive ? 'bg-raised text-text' : 'text-muted hover:text-text'
                }`
              }
            >
              {link.label}
            </NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-sm">
          <span className="text-muted">
            {user?.username} · {user?.role}
          </span>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              signOut();
              client.clear(); // the next user must not see this one's data
            }}
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1600px] flex-1 p-4">
        {/* keyed by path: leaving a broken page recovers */}
        <ErrorBoundary key={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
