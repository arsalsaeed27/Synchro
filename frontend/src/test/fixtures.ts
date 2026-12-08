import type { Geometry, Network, Run, Scenario, Summary, User } from '@/api/types';

export type TestRole = 'ADMIN' | 'ANALYST' | 'VIEWER';

export const users: Readonly<Record<TestRole, User>> = {
  ADMIN: { id: 1, username: 'admin', role: 'ADMIN' } as User,
  ANALYST: { id: 2, username: 'analyst', role: 'ANALYST' } as User,
  VIEWER: { id: 3, username: 'viewer', role: 'VIEWER' } as User,
};

export const network: Network = {
  id: 2,
  name: 'synchro_town',
  title: 'synthetic corridor',
  simulatable: true,
  junction_names: ['Bazaar Chowk'],
  center: [50, 50],
  bounds: [0, 0, 100, 100],
};

export const geometry: Geometry = {
  bounds: [0, 0, 100, 100],
  lanes: ['eb_0', 'eb_1'].map((id) => ({
    id,
    edge: 'eb',
    shape: [
      [0, 50],
      [100, 50],
    ],
    width: 3.2,
    allow: ['passenger'],
    speed: 13.9,
    name: 'Main Boulevard',
    one_way: false,
    school_zone: false,
  })),
  junctions: [],
  tls: [
    {
      id: 'J1',
      name: 'Bazaar Chowk',
      heads: [{ x: 50, y: 50, angle: 90, approach: 'E', link_indices: [0] }],
      phases: [{ name: 'E–W', approaches: ['E', 'W'], link_indices: [0] }],
    },
  ],
  crossings: [],
  bus_stops: [],
  school_zone: [],
  one_way: [],
  polygons: [],
};

export const scenario: Scenario = {
  id: 6,
  name: 'Rush hour (synchro_town)',
  network_id: 2,
  network_name: 'synchro_town',
  demand_type: 'RUSH_HOUR',
  duration_sec: 900,
  random_seed: 2026,
  start_time: '08:00',
  weather_setting: 'CLEAR',
  coordination_enabled: true,
  vehicle_mix: { car: 0.55, motorcycle: 0.3, rickshaw: 0.06, wagon: 0.04, bus: 0.03, truck: 0.02 },
  incidents: [],
  created_at: '2026-12-01T10:00:00Z',
};

export const summary: Summary = {
  avg_waiting_time_sec: 50,
  avg_queue_length: 10,
  max_queue_length: 40,
  avg_travel_time_sec: 180,
  throughput_veh: 2000,
  vehicles_entered: 0,
  vehicles_on_map: 0,
  vehicles_towed: 0,
  vehicles_completed: 500,
  duration_sec: 900,
};

export const run: Run = {
  id: 11,
  scenario_id: 6,
  scenario_name: scenario.name,
  network_id: 2,
  network_name: 'synchro_town',
  control_mode: 'ADAPTIVE',
  status: 'COMPLETED',
  speed: 'max',
  paused: false,
  auto_incidents: false,
  start_time: '08:00',
  weather_setting: 'CLEAR',
  weather_periods: [],
  mode_schedule: [{ from_sec: 0, mode: 'ADAPTIVE' }],
  events: [],
  weather: 'CLEAR',
  sim_time_sec: 900,
  duration_sec: 3600,
  error_message: null,
  created_at: '2026-12-02T10:00:00Z',
  started_at: '2026-12-02T10:00:01Z',
  ended_at: '2026-12-02T10:00:30Z',
  summary,
};
