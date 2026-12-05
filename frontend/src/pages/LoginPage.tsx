import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';

import { UnauthorizedError, errorMessage } from '@/api/errors';
import { useLogin } from '@/api/mutations';
import { useSession } from '@/api/session';
import { Field } from '@/components/Field';

export function LoginPage() {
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
    <main className="grid min-h-full lg:grid-cols-2">
      <section className="flex flex-col justify-center gap-3 border-border bg-header p-8 lg:border-r">
        <h1 className="text-5xl font-bold text-accent">SYNCHRO</h1>
        <p className="max-w-md text-lg">
          Adaptive traffic signals against today&apos;s fixed timers, simulated on Rawalpindi and
          Islamabad style junctions.
        </p>
        <p className="max-w-md text-muted">
          Build a scenario, watch it live, and compare waiting times.
        </p>
      </section>
      <section className="flex items-center justify-center p-8">
        <form onSubmit={submit} className="panel flex w-full max-w-sm flex-col gap-4">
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
          <button type="submit" className="btn-primary" disabled={login.isPending}>
            {login.isPending ? 'Signing in…' : 'Sign in'}
          </button>
          <p className="text-xs text-muted">
            Demo accounts: admin, analyst, viewer. Passwords are in backend/.env.example.
          </p>
        </form>
      </section>
    </main>
  );
}
