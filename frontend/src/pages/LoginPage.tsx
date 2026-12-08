import { Suspense, lazy, useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';

import { UnauthorizedError, errorMessage } from '@/api/errors';
import { useLogin } from '@/api/mutations';
import { useSession } from '@/api/session';
import { Field } from '@/components/Field';
import { webglUnavailable } from '@/three/webgl';

// loaded on its own, so the form appears without waiting for the 3D library
const LoginBackdrop = lazy(() => import('@/three/LoginBackdrop'));

export function LoginPage() {
  const [has3d] = useState(() => webglUnavailable() === null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const { token, signIn } = useSession();
  const login = useLogin();
  const navigate = useNavigate();
  const state = useLocation().state as { from?: string } | null;
  const target = state?.from ?? '/';

  if (token && !login.isSuccess) return <Navigate to={target} replace />;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate(
      { username, password },
      {
        onSuccess: (session) => {
          signIn(session.access_token, session.user);
          navigate(target, { replace: true });
        },
      },
    );
  };

  return (
    <main className="relative flex min-h-full items-center justify-center p-4 sm:justify-end sm:pr-[7vw]">
      <div className="fixed inset-0" aria-hidden="true">
        {has3d && (
          <Suspense fallback={null}>
            <LoginBackdrop />
          </Suspense>
        )}
      </div>
      <div className="pointer-events-none fixed inset-0 bg-black/[0.17]" />
      <form
        onSubmit={submit}
        className="relative flex w-full max-w-[360px] flex-col gap-6 rounded-[14px] border border-border bg-[rgba(20,21,26,0.93)] px-6 py-9"
      >
        <div className="flex items-center gap-3">
          <img src="/synchro-logo.svg" alt="SYNCHRO logo" width={44} height={44} />
          <h1 className="font-heading text-2xl font-bold tracking-wide">SYNCHRO</h1>
        </div>
        <h2 className="text-xl font-semibold">Sign in</h2>
        <Field label="Username">
          {(control) => (
            <input
              {...control}
              className="input"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
              }}
            />
          )}
        </Field>
        <Field label="Password">
          {(control) => (
            <input
              {...control}
              className="input"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
            />
          )}
        </Field>
        {login.error && (
          <p role="alert" className="text-sm text-bad-light">
            {login.error instanceof UnauthorizedError
              ? 'Wrong username or password.'
              : errorMessage(login.error)}
          </p>
        )}
        <button
          type="submit"
          className="btn-primary !bg-[#FFD23F] !text-[#14151a]"
          disabled={login.isPending}
        >
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </main>
  );
}
