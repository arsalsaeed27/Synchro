/**
 * The WebSocket protocol (HANDOFF.md section 5). OpenAPI does not describe it, so the types are
 * written by hand and every incoming message is checked at run time.
 */

// SC: static typing vs runtime checking — TypeScript types vanish at run time and the socket can
// deliver anything, so each field is verified before the value is given a type.

export type Stage = 'G' | 'Y' | 'R';
export type StreamStatus = 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'FAILED';
export type IncidentState = 'applied' | 'cleared' | 'rejected';

export interface Vehicle {
  readonly id: string;
  readonly x: number;
  readonly y: number;
  /** Degrees clockwise from north (SUMO). */
  readonly angle: number;
  readonly type: string;
  readonly speed: number;
  readonly braking: boolean;
}

export interface Signal {
  readonly phase: string;
  readonly stage: Stage;
  readonly elapsed: number;
}

export interface Kpis {
  readonly avg_wait: number;
  readonly queued: number;
  readonly throughput_vph: number;
  readonly vehicles: number;
}

export interface MetricSample {
  readonly sim_time_sec: number;
  readonly tls_id: string;
  readonly queue_length: number;
  readonly avg_waiting_time_sec: number;
  readonly throughput_veh: number;
}

export interface RunSummary {
  readonly avg_waiting_time_sec: number;
  readonly avg_queue_length: number;
  readonly max_queue_length: number;
  readonly avg_travel_time_sec: number;
  readonly throughput_veh: number;
  readonly vehicles_completed: number;
  readonly duration_sec: number;
}

// SC: discriminated union — `type` tells the members apart; a `switch` on it narrows to one member
// (the checked analogue of Java's `instanceof` downcast).
export type StreamMessage =
  | {
      readonly type: 'status';
      readonly run_id: number;
      readonly status: StreamStatus;
      readonly speed: string;
      readonly paused: boolean;
      readonly t: number;
    }
  | {
      readonly type: 'snapshot';
      readonly t: number;
      readonly vehicles: readonly Vehicle[];
      readonly signals: Readonly<Record<string, Signal>>;
      readonly queues: Readonly<Record<string, Readonly<Record<string, number>>>>;
      readonly kpis: Kpis;
    }
  | {
      readonly type: 'decision';
      readonly t: number;
      readonly junction: string;
      readonly tls_id: string;
      readonly action: string;
      readonly to: string;
      readonly reason: string;
    }
  | { readonly type: 'metrics'; readonly t: number; readonly samples: readonly MetricSample[] }
  | {
      readonly type: 'incident';
      readonly t: number;
      readonly id: number;
      readonly state: IncidentState;
      readonly incident_type?: string;
      readonly edge?: string;
      readonly reason?: string;
    }
  | {
      readonly type: 'run_end';
      readonly status: 'COMPLETED' | 'FAILED';
      readonly summary: RunSummary | null;
      readonly error?: string;
    };

export type Snapshot = Extract<StreamMessage, { type: 'snapshot' }>;
export type DecisionMessage = Extract<StreamMessage, { type: 'decision' }>;
export type RunEndMessage = Extract<StreamMessage, { type: 'run_end' }>;

export type ParseResult =
  | { readonly ok: true; readonly message: StreamMessage }
  | { readonly ok: false; readonly reason: 'invalid' | 'unknown'; readonly detail: string };
