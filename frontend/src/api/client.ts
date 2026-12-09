/** A small typed fetch client: JWT attached, errors parsed, 401 ends the session. */
import { API_BASE_URL } from './config';
import { NetworkError, toApiError } from './errors';
import { useSession } from './session';

interface Options {
  readonly method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  readonly body?: unknown;
  readonly query?: Readonly<Record<string, string | number | undefined>>;
  readonly signal?: AbortSignal;
}

export interface Reply<T> {
  readonly status: number;
  readonly data: T;
}

function url(path: string, query: Options['query']): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined) params.set(key, String(value));
  }
  const search = params.toString();
  const base = API_BASE_URL || window.location.origin;
  return `${base}/api${path}${search ? `?${search}` : ''}`;
}

// SC: generics — the caller states the response type once and gets it back typed. The type is a
// compile-time promise taken from the OpenAPI schema; it is not checked at run time (unlike the
// WebSocket messages, see live/messages.ts).
export async function send<T>(path: string, options: Options = {}): Promise<Reply<T>> {
  const { token } = useSession.getState();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';

  const init: RequestInit = { method: options.method ?? 'GET', headers };
  if (options.body !== undefined) init.body = JSON.stringify(options.body);
  if (options.signal) init.signal = options.signal;

  let response: Response;
  try {
    response = await fetch(url(path, options.query), init);
  } catch (cause) {
    if (options.signal?.aborted) throw cause;
    throw new NetworkError(cause);
  }

  let data: unknown;
  try {
    data = response.status === 204 ? undefined : await response.json();
  } catch {
    data = undefined; // e.g. a proxy's HTML error page
  }
  if (!response.ok) {
    // an expired or revoked token; the auth guard then shows the login page
    if (response.status === 401 && token) useSession.getState().signOut();
    throw toApiError(response.status, data);
  }
  return { status: response.status, data: data as T };
}

/** Like `send`, for the common case where only the body matters. */
export async function request<T>(path: string, options: Options = {}): Promise<T> {
  return (await send<T>(path, options)).data;
}
