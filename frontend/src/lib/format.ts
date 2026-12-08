import type { ControlMode, DemandType, IncidentType } from '@/api/types';

export const MODE_LABEL: Readonly<Record<ControlMode, string>> = {
  ADAPTIVE: 'Adaptive',
  FIXED_TIMER: 'Fixed timer',
};

export const DEMAND_LABEL: Readonly<Record<DemandType, string>> = {
  ROUTINE: 'Routine',
  RUSH_HOUR: 'Rush hour',
  SCHOOL_DISMISSAL: 'School dismissal',
  UNEVEN: 'Uneven demand',
};

export const INCIDENT_LABEL: Readonly<Record<IncidentType, string>> = {
  LANE_CLOSURE: 'Lane closure',
  ROAD_BLOCKAGE: 'Road closure (old)',
  ROAD_WORKS: 'Road works',
  SPEED_RESTRICTION: 'Speed restriction',
  DEMAND_SURGE: 'Demand surge',
  EMERGENCY_VEHICLE: 'Ambulance',
  BREAKDOWN: 'Breakdown',
  ACCIDENT: 'Accident',
  RAIN: 'Rain',
  LOCAL_RAIN: 'Local rain',
  SMOG: 'Smog',
};

/** Label for an incident type that arrived as plain text (the stream). */
export const incidentLabel = (type: string): string =>
  (INCIDENT_LABEL as Readonly<Record<string, string | undefined>>)[type] ?? type;

export const number = (value: number, digits = 1): string =>
  value.toLocaleString('en-GB', { maximumFractionDigits: digits });

/** Simulation seconds as m:ss. */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

export const dateTime = (iso: string): string =>
  new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
