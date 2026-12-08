/** Canvas colours (canvas cannot read Tailwind classes). Same tokens as tailwind.config.ts. */
import type { Geometry } from '@/api/types';
import type { Signal, Stage, Vehicle } from '@/live/messages';

export const COLOURS = {
  bg: '#0E1116',
  asphalt: '#2A313C',
  junction: '#313946',
  footpath: '#1F252D',
  marking: '#9AA4B2',
  text: '#E6EDF3',
  info: '#79C0FF',
  good: '#3FB950',
  amber: '#F2A93B',
  bad: '#F85149',
} as const;

export const STAGE_COLOURS: Readonly<Record<Stage, string>> = {
  G: COLOURS.good,
  Y: COLOURS.amber,
  R: COLOURS.bad,
};

/** A head shows the stage if its approach belongs to the active phase, otherwise red. */
export function headStage(
  tls: Geometry['tls'][number],
  approach: string,
  signal: Signal | undefined,
): Stage | null {
  if (!signal) return null;
  const phase = tls.phases.find((p) => p.name === signal.phase);
  return phase?.approaches.includes(approach) ? signal.stage : 'R';
}

export function headColour(
  tls: Geometry['tls'][number],
  approach: string,
  signal: Signal | undefined,
): string {
  const stage = headStage(tls, approach, signal);
  return stage ? STAGE_COLOURS[stage] : COLOURS.marking;
}

export type ColourMode = 'speed' | 'type';

export const TYPE_COLOURS: Readonly<Record<string, string>> = {
  car: '#79C0FF',
  motorcycle: '#D2A8FF',
  rickshaw: '#56D4DD',
  wagon: '#E6EDF3',
  bus: '#A5B4FC',
  truck: '#C9A27E',
  ambulance: '#FFFFFF',
  breakdown: '#F2B01E',
  wreck: '#FF4FA3',
};

export const SPEED_LEGEND = [
  { label: 'stopped', colour: COLOURS.bad },
  { label: 'slow', colour: COLOURS.amber },
  { label: 'moving', colour: COLOURS.good },
] as const;

const SLOW_BELOW_MPS = 5;
const STOPPED_BELOW_MPS = 0.5;

export function vehicleColour(vehicle: Vehicle, mode: ColourMode): string {
  if (vehicle.type === 'ambulance') return '#FFFFFF';
  // stalled vehicles keep their own colour so they stand out from the queue behind them
  if (vehicle.type === 'breakdown') return '#F2B01E';
  if (vehicle.type === 'wreck') return '#FF4FA3';
  if (vehicle.type === 'works') return '#FF7A1A';
  if (mode === 'type') return TYPE_COLOURS[vehicle.type] ?? COLOURS.text;
  if (vehicle.speed < STOPPED_BELOW_MPS) return COLOURS.bad;
  return vehicle.speed < SLOW_BELOW_MPS ? COLOURS.amber : COLOURS.good;
}

/** Length and width in metres, as in sumo/networks/common/vtypes.add.xml (approximately). */
export const VEHICLE_SIZE: Readonly<Record<string, readonly [number, number]>> = {
  car: [4.5, 1.8],
  motorcycle: [2.0, 0.8],
  rickshaw: [2.8, 1.4],
  wagon: [5.0, 1.9],
  bus: [11, 2.5],
  truck: [8.5, 2.4],
  ambulance: [6, 2.2],
  breakdown: [4.5, 1.8],
  wreck: [4.5, 1.8],
};
