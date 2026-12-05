/** Where the API lives. Empty means "same origin" (the Vite dev server proxies /api and /ws). */
const base: unknown = import.meta.env.VITE_API_BASE_URL;

export const API_BASE_URL = typeof base === 'string' ? base.replace(/\/+$/, '') : '';

/** URL of a run's live stream, with the token (browsers cannot set WebSocket headers). */
export function streamUrl(runId: number, token: string): string {
  const origin = new URL(API_BASE_URL || window.location.origin, window.location.origin);
  const scheme = origin.protocol === 'https:' ? 'wss:' : 'ws:';
  const path = origin.pathname.replace(/\/+$/, '');
  return `${scheme}//${origin.host}${path}/ws/runs/${runId}?token=${encodeURIComponent(token)}`;
}
