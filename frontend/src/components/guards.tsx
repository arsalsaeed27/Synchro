import { Navigate, Outlet, useLocation } from 'react-router-dom';

import { useSession } from '@/api/session';
import type { Role } from '@/api/types';
import { ForbiddenPage } from '@/pages/ForbiddenPage';

/** Signed-out visitors (including an expired session) go to the login page and come back after. */
export function RequireAuth() {
  const token = useSession((s) => s.token);
  const location = useLocation();
  if (!token) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}

/** Hides pages a role cannot use. The server still enforces it (403). */
export function RequireRole({ roles }: { roles: readonly Role[] }) {
  const role = useSession((s) => s.user?.role);
  return role && roles.includes(role) ? <Outlet /> : <ForbiddenPage />;
}
