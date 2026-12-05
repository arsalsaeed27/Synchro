import {
  MAX_DECISIONS,
  MAX_KPI_POINTS,
  MAX_QUEUE_POINTS,
  type KpiPoint,
  type LiveState,
  type QueuePoint,
} from './state';
import type { Snapshot, StreamMessage } from './messages';

const KPI_INTERVAL_SEC = 5;

/** Append and keep only the newest `limit` items (the buffers must not grow with the run). */
function capped<T>(items: readonly T[], item: T, limit: number): readonly T[] {
  return [...items.slice(Math.max(0, items.length + 1 - limit)), item];
}

function kpiSeries(points: readonly KpiPoint[], snapshot: Snapshot): readonly KpiPoint[] {
  const last = points.at(-1);
  if (last && snapshot.t - last.t < KPI_INTERVAL_SEC) return points;
  const { avg_wait, queued, vehicles } = snapshot.kpis;
  return capped(points, { t: snapshot.t, avgWait: avg_wait, queued, vehicles }, MAX_KPI_POINTS);
}

// SC: immutability — never mutates `state`; every change builds new objects, so React and the
// canvas can detect it by comparing references (Java: returning a new record with `with...`).
export function reduce(state: LiveState, message: StreamMessage, now: number): LiveState {
  switch (message.type) {
    case 'status':
      return {
        ...state,
        status: message.status,
        speed: message.speed,
        paused: message.paused,
        t: Math.max(state.t, message.t),
      };
    case 'snapshot':
      // a late or repeated frame (reconnect, cached last frame) must not move time backwards
      if (state.current && message.t <= state.current.snapshot.t) return state;
      return {
        ...state,
        status: 'RUNNING',
        t: message.t,
        previous: state.current,
        current: { snapshot: message, receivedAt: now },
        kpis: kpiSeries(state.kpis, message),
      };
    case 'decision':
      return {
        ...state,
        seq: state.seq + 1,
        decisions: [{ ...message, seq: state.seq }, ...state.decisions.slice(0, MAX_DECISIONS - 1)],
      };
    case 'metrics': {
      const point: QueuePoint = {
        t: message.t,
        queues: Object.fromEntries(message.samples.map((s) => [s.tls_id, s.queue_length])),
      };
      if (state.queues.some((p) => p.t === point.t)) return state;
      return { ...state, queues: capped(state.queues, point, MAX_QUEUE_POINTS) };
    }
    case 'incident': {
      const known = state.incidents[message.id];
      return {
        ...state,
        incidents: {
          ...state.incidents,
          [message.id]: {
            id: message.id,
            state: message.state,
            t: message.t,
            type: message.incident_type ?? known?.type,
            edge: message.edge ?? known?.edge,
            reason: message.reason,
          },
        },
      };
    }
    case 'run_end':
      return { ...state, status: message.status, paused: false, end: message };
  }
}
