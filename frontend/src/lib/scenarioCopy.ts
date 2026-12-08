/**
 * The seed belongs to a scenario, not to a run (POST /runs has none). When the launcher changes it,
 * it runs a copy of the scenario with the new value.
 */
import type { Incident, IncidentIn, Scenario, ScenarioCreate } from '@/api/types';

import { LIMITS, takesLane } from './validation';

function incidentIn(i: Incident): IncidentIn {
  return {
    type: i.type,
    target_edge_id: i.target_edge_id,
    start_at_sec: i.start_at_sec,
    duration_sec: i.duration_sec,
    ...(i.type === 'DEMAND_SURGE' ||
    i.type === 'SPEED_RESTRICTION' ||
    i.type === 'ACCIDENT' ||
    i.type === 'ROAD_WORKS'
      ? { severity: i.severity }
      : {}),
    ...(takesLane(i.type) && i.lane_index !== null ? { lane_index: i.lane_index } : {}),
  };
}

export function scenarioCopy(scenario: Scenario, seed: number): ScenarioCreate {
  const suffix = ` (seed ${seed})`;
  return {
    name: scenario.name.slice(0, LIMITS.nameMax - suffix.length) + suffix,
    network_id: scenario.network_id,
    demand_type: scenario.demand_type,
    duration_sec: scenario.duration_sec,
    random_seed: seed,
    coordination_enabled: true, // locked: adaptive runs coordinate
    vehicle_mix: scenario.vehicle_mix,
    start_time: scenario.start_time,
    weather_setting: scenario.weather_setting,
    incidents: scenario.incidents.map(incidentIn),
  };
}
