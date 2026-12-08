/**
 * Form validation that mirrors the backend (scenario_service.py, incident_rules.py), so mistakes
 * show next to the field before anything is sent. The server remains the authority.
 */
import type { IncidentIn, IncidentType } from '@/api/types';
import type { Road } from '@/map/geometry';

export const LIMITS = {
  nameMax: 120,
  scenarioSec: [60, 7200],
  seed: [0, 2 ** 31 - 1],
  incidentSec: [10, 3600],
  surge: [1, 10], // lower bound excluded
  speedKmh: [5, 50],
  mixTolerance: 0.001,
  maxIncidents: 20,
} as const;

export const VEHICLE_TYPES = ['car', 'motorcycle', 'rickshaw', 'wagon', 'bus', 'truck'] as const;

/** Percentages, as the sliders show them. The default mix of the backend. */
export const DEFAULT_MIX: Readonly<Record<string, number>> = {
  car: 55,
  motorcycle: 30,
  rickshaw: 6,
  wagon: 4,
  bus: 3,
  truck: 2,
};

export type Errors = Readonly<Record<string, string>>;

/** Text from a form field. Everything is a string until validated. */
export interface IncidentDraft {
  readonly key: number;
  readonly type: IncidentType;
  readonly edge: string;
  readonly start: string;
  readonly duration: string;
  readonly severity: string;
  readonly lane: string;
}

let nextKey = 1;

export function newIncident(type: IncidentType = 'LANE_CLOSURE'): IncidentDraft {
  return {
    key: nextKey++,
    type,
    edge: '',
    start: '0',
    duration: '300',
    severity: defaultSeverity(type),
    lane: '',
  };
}

export const defaultSeverity = (type: IncidentType): string =>
  type === 'DEMAND_SURGE'
    ? '2.5'
    : type === 'SPEED_RESTRICTION'
      ? '10'
      : type === 'ACCIDENT'
        ? '2'
        : isLocalWeather(type)
          ? '80'
          : '';

/** Rain or smog over an area around a road; its severity is the radius. */
export const isLocalWeather = (type: string): boolean => type === 'LOCAL_RAIN' || type === 'SMOG';

/** Incident types that happen in one lane. */
export const takesLane = (type: string): boolean =>
  type === 'LANE_CLOSURE' || type === 'BREAKDOWN' || type === 'ACCIDENT';

// SC: type conversion at the boundary — explicit and strict: "12abc", "1.5" and "" are errors,
// where Number() or parseInt() would silently give 0, 1.5 or 12.
export function toInteger(text: string): number | null {
  return /^\s*\d+\s*$/.test(text) ? Number(text) : null;
}

export function toDecimal(text: string): number | null {
  return /^\s*\d+(\.\d+)?\s*$/.test(text) ? Number(text) : null;
}

const within = (value: number | null, [low, high]: readonly [number, number]): value is number =>
  value !== null && value >= low && value <= high;

export interface IncidentCheck {
  readonly errors: Errors;
  readonly value: IncidentIn | null;
}

/**
 * `scenarioSec` bounds the start time of a scheduled incident; pass null for a live one, which
 * starts now.
 */
export function checkIncident(
  draft: IncidentDraft,
  scenarioSec: number | null,
  roads: readonly Road[],
): IncidentCheck {
  const errors: Record<string, string> = {};
  const road = roads.find((r) => r.edge === draft.edge);
  if (!road) errors.edge = 'Choose a road of this network.';

  const duration = toInteger(draft.duration);
  if (!within(duration, LIMITS.incidentSec)) errors.duration = 'Whole seconds from 10 to 3600.';

  let start = 0;
  if (scenarioSec !== null) {
    const value = toInteger(draft.start);
    if (value === null || value >= scenarioSec) {
      errors.start = `Whole seconds from 0 to ${scenarioSec - 1}.`;
    } else start = value;
  }

  const extra: { severity?: number; lane_index?: number } = {};
  if (takesLane(draft.type)) {
    const lane = toInteger(draft.lane);
    if (lane === null || (road && !road.carLanes.includes(lane))) errors.lane = 'Choose a lane.';
    else extra.lane_index = lane;
  }
  if (draft.type === 'DEMAND_SURGE') {
    const severity = toDecimal(draft.severity);
    const [low, high] = LIMITS.surge;
    if (severity === null || severity <= low || severity > high) {
      errors.severity = 'A multiplier above 1, up to 10.';
    } else extra.severity = severity;
  }
  if (draft.type === 'SPEED_RESTRICTION') {
    const severity = toDecimal(draft.severity);
    if (!within(severity, LIMITS.speedKmh)) errors.severity = 'A speed from 5 to 50 km/h.';
    else extra.severity = severity;
  }

  if (draft.type === 'ACCIDENT') {
    const vehicles = toInteger(draft.severity);
    if (vehicles !== 2 && vehicles !== 3) errors.severity = '2 or 3 vehicles.';
    else extra.severity = vehicles;
  }

  if (isLocalWeather(draft.type)) {
    const radius = toDecimal(draft.severity);
    if (radius === null || radius < 30 || radius > 200) errors.severity = '30 to 200 metres.';
    else extra.severity = radius;
  }

  const ok = Object.keys(errors).length === 0 && duration !== null;
  return {
    errors,
    value: ok
      ? {
          type: draft.type,
          target_edge_id: draft.edge,
          start_at_sec: start,
          duration_sec: duration,
          ...extra,
        }
      : null,
  };
}
