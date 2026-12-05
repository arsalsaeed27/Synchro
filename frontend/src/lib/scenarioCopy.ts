/**
 * Seed and coordination belong to a scenario, not to a run (POST /runs has neither). When the
 * launcher changes them it runs a copy of the scenario with the new values.
 */
import type { Incident, IncidentIn, Scenario, ScenarioCreate } from '@/api/types';

import { LIMITS } from './validation';

function incidentIn(i: Incident): IncidentIn {
  return {
    type: i.type,
    target_edge_id: i.target_edge_id,
    start_at_sec: i.start_at_sec,
    duration_sec: i.duration_sec,
    ...(i.type === 'DEMAND_SURGE' || i.type === 'SPEED_RESTRICTION'
      ? { severity: i.severity }
      : {}),
    ...(i.type === 'LANE_CLOSURE' && i.lane_index !== null ? { lane_index: i.lane_index } : {}),
  };
}

export function scenarioCopy(
  scenario: Scenario,
  seed: number,
  coordination: boolean,
): ScenarioCreate {
  const suffix = ` (seed ${seed}${coordination ? '' : ', no coordination'})`;
  return {
    name: scenario.name.slice(0, LIMITS.nameMax - suffix.length) + suffix,
    network_id: scenario.network_id,
    demand_type: scenario.demand_type,
    duration_sec: scenario.duration_sec,
    random_seed: seed,
    coordination_enabled: coordination,
    vehicle_mix: scenario.vehicle_mix,
    incidents: scenario.incidents.map(incidentIn),
  };
}
