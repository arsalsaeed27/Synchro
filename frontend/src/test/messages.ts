/** Real stream messages, copied from HANDOFF.md section 5. */
export const raw = {
  status: { type: 'status', run_id: 3, status: 'QUEUED', speed: '6x', paused: false, t: 0 },
  snapshot: {
    type: 'snapshot',
    t: 15.0,
    vehicles: [
      ['veh00001', 1263.67, 294.2, 270.0, 'motorcycle', 11.46, false],
      ['veh00002', 1098.4, 159.99, 0.0, 'car', 12.94, false],
    ],
    signals: { J1: { phase: 'E–W', stage: 'G', elapsed: 15.0 } },
    queues: { J1: { E: 0, N: 0 } },
    kpis: { avg_wait: 0.0, queued: 0, throughput_vph: 0, vehicles: 13 },
  },
  decision: {
    type: 'decision',
    t: 20,
    junction: 'Mall Chowk',
    tls_id: 'J3',
    action: 'SWITCH',
    to: 'N–S',
    reason: 'SWITCH → N–S: queue 0 veh vs 0 on E–W (score 1.6 vs 0.8)',
  },
  metrics: {
    type: 'metrics',
    t: 10,
    samples: [
      {
        sim_time_sec: 10,
        tls_id: 'J1',
        queue_length: 4,
        avg_waiting_time_sec: 0.0,
        throughput_veh: 0,
      },
    ],
  },
  incident: {
    type: 'incident',
    t: 35.0,
    id: 1,
    incident_type: 'LANE_CLOSURE',
    state: 'applied',
    edge: 'eb_j2_u',
  },
  rejected: { type: 'incident', t: 40.0, id: 2, state: 'rejected', reason: 'no such lane' },
  stopped: { type: 'run_end', status: 'FAILED', summary: null, error: 'Stopped by user' },
} as const;
