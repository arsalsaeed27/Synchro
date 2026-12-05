/** Turn socket text into a StreamMessage, or say why it was refused. Never throws. */
import { Invalid, bool, list, mapValues, num, oneOf, record, str, type Json } from './guards';
import type {
  MetricSample,
  ParseResult,
  RunSummary,
  Signal,
  StreamMessage,
  Vehicle,
} from './messages';

const STATUSES = ['QUEUED', 'RUNNING', 'COMPLETED', 'FAILED'] as const;

// SC: type conversion at the boundary — the compact array becomes a named, typed object here and
// nowhere else.
function vehicle(value: unknown): Vehicle {
  const [id, x, y, angle, type, speed, braking] = list(value, 'vehicle');
  return {
    id: str(id, 'vehicle id'),
    x: num(x, 'vehicle x'),
    y: num(y, 'vehicle y'),
    angle: num(angle, 'vehicle angle'),
    type: str(type, 'vehicle type'),
    speed: num(speed, 'vehicle speed'),
    braking: bool(braking, 'vehicle braking'),
  };
}

function signal(value: unknown, name: string): Signal {
  const s = record(value, name);
  return {
    phase: str(s.phase, `${name}.phase`),
    stage: oneOf(s.stage, ['G', 'Y', 'R'], `${name}.stage`),
    elapsed: num(s.elapsed, `${name}.elapsed`),
  };
}

function sample(value: unknown): MetricSample {
  const s = record(value, 'sample');
  return {
    sim_time_sec: num(s.sim_time_sec, 'sim_time_sec'),
    tls_id: str(s.tls_id, 'tls_id'),
    queue_length: num(s.queue_length, 'queue_length'),
    avg_waiting_time_sec: num(s.avg_waiting_time_sec, 'avg_waiting_time_sec'),
    throughput_veh: num(s.throughput_veh, 'throughput_veh'),
  };
}

function summary(value: unknown): RunSummary | null {
  if (value === null) return null;
  const s = record(value, 'summary');
  return {
    avg_waiting_time_sec: num(s.avg_waiting_time_sec, 'avg_waiting_time_sec'),
    avg_queue_length: num(s.avg_queue_length, 'avg_queue_length'),
    max_queue_length: num(s.max_queue_length, 'max_queue_length'),
    avg_travel_time_sec: num(s.avg_travel_time_sec, 'avg_travel_time_sec'),
    throughput_veh: num(s.throughput_veh, 'throughput_veh'),
    vehicles_completed: num(s.vehicles_completed, 'vehicles_completed'),
    duration_sec: num(s.duration_sec, 'duration_sec'),
  };
}

type Parser = (m: Json) => StreamMessage;

const PARSERS: Readonly<Record<StreamMessage['type'], Parser>> = {
  status: (m) => ({
    type: 'status',
    run_id: num(m.run_id, 'run_id'),
    status: oneOf(m.status, STATUSES, 'status'),
    speed: str(m.speed, 'speed'),
    paused: bool(m.paused, 'paused'),
    t: num(m.t, 't'),
  }),
  snapshot: (m) => {
    const kpis = record(m.kpis, 'kpis');
    return {
      type: 'snapshot',
      t: num(m.t, 't'),
      vehicles: list(m.vehicles, 'vehicles').map(vehicle),
      signals: mapValues(m.signals, 'signals', signal),
      queues: mapValues(m.queues, 'queues', (v, name) => mapValues(v, name, num)),
      kpis: {
        avg_wait: num(kpis.avg_wait, 'avg_wait'),
        queued: num(kpis.queued, 'queued'),
        throughput_vph: num(kpis.throughput_vph, 'throughput_vph'),
        vehicles: num(kpis.vehicles, 'vehicles'),
      },
    };
  },
  decision: (m) => ({
    type: 'decision',
    t: num(m.t, 't'),
    junction: str(m.junction, 'junction'),
    tls_id: str(m.tls_id, 'tls_id'),
    action: str(m.action, 'action'),
    to: str(m.to, 'to'),
    reason: str(m.reason, 'reason'),
  }),
  metrics: (m) => ({
    type: 'metrics',
    t: num(m.t, 't'),
    samples: list(m.samples, 'samples').map(sample),
  }),
  incident: (m) => ({
    type: 'incident',
    t: num(m.t, 't'),
    id: num(m.id, 'id'),
    state: oneOf(m.state, ['applied', 'cleared', 'rejected'], 'state'),
    // a rejected incident may come without these
    ...(m.incident_type === undefined
      ? {}
      : { incident_type: str(m.incident_type, 'incident_type') }),
    ...(m.edge === undefined ? {} : { edge: str(m.edge, 'edge') }),
    ...(m.reason === undefined ? {} : { reason: str(m.reason, 'reason') }),
  }),
  run_end: (m) => ({
    type: 'run_end',
    status: oneOf(m.status, ['COMPLETED', 'FAILED'], 'status'),
    summary: summary(m.summary),
    ...(m.error === undefined ? {} : { error: str(m.error, 'error') }),
  }),
};

function isKnown(type: string): type is StreamMessage['type'] {
  return Object.hasOwn(PARSERS, type);
}

export function parseMessage(text: string): ParseResult {
  try {
    const body = record(JSON.parse(text), 'message');
    const type = str(body.type, 'type');
    if (!isKnown(type)) {
      return { ok: false, reason: 'unknown', detail: `unknown message type "${type}"` };
    }
    return { ok: true, message: PARSERS[type](body) };
  } catch (error) {
    if (error instanceof Invalid || error instanceof SyntaxError) {
      return { ok: false, reason: 'invalid', detail: error.message };
    }
    throw error;
  }
}
