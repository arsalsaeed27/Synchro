/**
 * Scenario presets: the only place their times and demand are written down. A preset sets timing
 * and demand only, never incidents, weather or the vehicle mix.
 */
import type { DemandType } from '@/api/types';

export interface ScenarioPreset {
  readonly id: string;
  readonly label: string;
  readonly startTime: string; // "HH:MM", 24-hour
  readonly durationSec: number;
  readonly demand: DemandType;
  /** Said under the picker. */
  readonly note: string;
}

export const PRESETS: readonly ScenarioPreset[] = [
  {
    id: 'morning',
    label: 'Morning rush',
    startTime: '07:00',
    durationSec: 7200, // to 09:00
    demand: 'RUSH_HOUR',
    note: '07:00 to 09:00, high demand',
  },
  {
    id: 'school',
    label: 'School dismissal',
    startTime: '13:30',
    durationSec: 3600, // to 14:30
    demand: 'SCHOOL_DISMISSAL',
    note: '13:30 to 14:30, high demand',
  },
  {
    id: 'office',
    label: 'Office departure',
    startTime: '17:00',
    durationSec: 7200, // to 19:00
    demand: 'RUSH_HOUR',
    note: '17:00 to 19:00, high demand',
  },
  {
    id: 'night',
    label: 'Night',
    startTime: '23:00',
    // a run may last two hours at most, so the night ends at 01:00 rather than 02:00
    durationSec: 7200,
    demand: 'ROUTINE',
    note: '23:00 to 01:00, low demand: signals run the fixed timer',
  },
];

export const CUSTOM = 'custom';
