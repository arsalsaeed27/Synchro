/** The scenario form as data: draft, validation and conversion to the request body. */
import type { DemandType, Scenario, ScenarioCreate } from '@/api/types';
import type { Road } from '@/map/geometry';

import {
  DEFAULT_MIX,
  LIMITS,
  VEHICLE_TYPES,
  checkIncident,
  newIncident,
  toInteger,
  type Errors,
  type IncidentDraft,
} from './validation';

export interface ScenarioDraft {
  readonly name: string;
  readonly networkId: number | null;
  readonly demand: DemandType;
  readonly duration: string;
  readonly seed: string;
  readonly startTime: string;
  readonly weather: Scenario['weather_setting'];
  readonly mix: Readonly<Record<string, number>>;
  readonly incidents: readonly IncidentDraft[];
}

export const emptyDraft: ScenarioDraft = {
  name: '',
  networkId: null,
  demand: 'RUSH_HOUR',
  duration: '3600',
  seed: '2026',
  startTime: '08:00',
  weather: 'CLEAR',
  mix: DEFAULT_MIX,
  incidents: [],
};

export function draftFrom(scenario: Scenario): ScenarioDraft {
  return {
    name: scenario.name,
    networkId: scenario.network_id,
    demand: scenario.demand_type,
    duration: String(scenario.duration_sec),
    seed: String(scenario.random_seed),
    startTime: scenario.start_time,
    weather: scenario.weather_setting,
    mix: Object.fromEntries(
      VEHICLE_TYPES.map((t) => [t, Math.round((scenario.vehicle_mix[t] ?? 0) * 1000) / 10]),
    ),
    incidents: scenario.incidents.map((i) => ({
      ...newIncident(i.type),
      edge: i.target_edge_id,
      start: String(i.start_at_sec),
      duration: String(i.duration_sec),
      severity: ['DEMAND_SURGE', 'SPEED_RESTRICTION', 'ACCIDENT', 'ROAD_WORKS'].includes(i.type)
        ? String(i.severity)
        : '',
      lane: i.lane_index === null ? '' : String(i.lane_index),
    })),
  };
}

/** Running total of the sliders, in percent. */
export const mixTotal = (mix: ScenarioDraft['mix']): number =>
  Math.round(Object.values(mix).reduce((sum, v) => sum + v, 0) * 10) / 10;

export const mixIsValid = (mix: ScenarioDraft['mix']): boolean =>
  Object.values(mix).every((v) => v >= 0) &&
  Math.abs(mixTotal(mix) / 100 - 1) <= LIMITS.mixTolerance + 1e-9;

export interface ScenarioCheck {
  readonly errors: Errors;
  readonly value: ScenarioCreate | null;
}

export function checkScenario(draft: ScenarioDraft, roads: readonly Road[]): ScenarioCheck {
  const errors: Record<string, string> = {};
  const name = draft.name.trim();
  if (!name) errors.name = 'Give the scenario a name.';
  else if (name.length > LIMITS.nameMax) errors.name = `At most ${LIMITS.nameMax} characters.`;
  if (draft.networkId === null) errors.networkId = 'Choose a network.';

  const duration = toInteger(draft.duration);
  const [shortest, longest] = LIMITS.scenarioSec;
  if (duration === null || duration < shortest || duration > longest) {
    errors.duration = `Whole seconds from ${shortest} to ${longest}.`;
  }
  const seed = toInteger(draft.seed);
  if (seed === null || seed > LIMITS.seed[1])
    errors.seed = `A whole number from 0 to ${LIMITS.seed[1]}.`;
  if (!mixIsValid(draft.mix))
    errors.mix = `The shares must add up to 100 % (now ${mixTotal(draft.mix)} %).`;
  if (draft.incidents.length > LIMITS.maxIncidents) {
    errors.incidents = `At most ${LIMITS.maxIncidents} incidents.`;
  }

  const incidents = draft.incidents.map((incident, index) => {
    // with an invalid duration, check start times against the longest possible one
    const check = checkIncident(incident, errors.duration ? longest : duration, roads);
    for (const [field, message] of Object.entries(check.errors)) {
      errors[`incidents.${index}.${field}`] = message;
    }
    return check.value;
  });

  if (
    Object.keys(errors).length > 0 ||
    draft.networkId === null ||
    duration === null ||
    seed === null
  ) {
    return { errors, value: null };
  }
  return {
    errors,
    value: {
      name,
      network_id: draft.networkId,
      demand_type: draft.demand,
      duration_sec: duration,
      random_seed: seed,
      coordination_enabled: true,
      start_time: draft.startTime || '08:00',
      weather_setting: draft.weather,
      vehicle_mix: Object.fromEntries(VEHICLE_TYPES.map((t) => [t, (draft.mix[t] ?? 0) / 100])),
      incidents: incidents.filter((i) => i !== null),
    },
  };
}
