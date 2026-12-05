/** The live run as data, and the pure function that advances it by one stream message. */
import type {
  DecisionMessage,
  IncidentState,
  RunEndMessage,
  Snapshot,
  StreamStatus,
} from './messages';

export const MAX_DECISIONS = 100;
export const MAX_KPI_POINTS = 300;
export const MAX_QUEUE_POINTS = 60; // ten simulated minutes at one sample per 10 s

export interface Frame {
  readonly snapshot: Snapshot;
  /** Wall clock (ms) at arrival, for interpolation. */
  readonly receivedAt: number;
}

export interface KpiPoint {
  readonly t: number;
  readonly avgWait: number;
  readonly queued: number;
  readonly vehicles: number;
}

/** Queue length per junction (tls id) at one sample time. */
export interface QueuePoint {
  readonly t: number;
  readonly queues: Readonly<Record<string, number>>;
}

export interface LiveIncident {
  readonly id: number;
  readonly state: IncidentState;
  readonly t: number;
  readonly type?: string | undefined;
  readonly edge?: string | undefined;
  readonly reason?: string | undefined;
}

export interface LiveDecision extends DecisionMessage {
  /** Running number, a stable React key. */
  readonly seq: number;
}

export interface LiveState {
  readonly status: StreamStatus | null;
  readonly speed: string;
  readonly paused: boolean;
  readonly t: number;
  readonly previous: Frame | null;
  readonly current: Frame | null;
  readonly decisions: readonly LiveDecision[]; // newest first
  readonly kpis: readonly KpiPoint[];
  readonly queues: readonly QueuePoint[];
  readonly incidents: Readonly<Record<number, LiveIncident>>;
  readonly end: RunEndMessage | null;
  readonly seq: number;
}

export const initialLiveState: LiveState = {
  status: null,
  speed: '',
  paused: false,
  t: 0,
  previous: null,
  current: null,
  decisions: [],
  kpis: [],
  queues: [],
  incidents: {},
  end: null,
  seq: 0,
};
