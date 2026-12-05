/**
 * Pedestrians at crossings. The stream does not carry them one by one, only how many wait
 * (queues[tls].P) and the signal. The figures show exactly that: as many stand at the kerbs as are
 * waiting, and those who were waiting cross when the WALK phase turns green.
 */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';

import { signalisedJunctions } from '../cameraPresets';
import { add, leftOf, length, mean, scale, sub, unit } from './planar';

export const WALK_SPEED = 1.3; // m/s
export const MAX_PEDESTRIANS = 24; // per crossing

export interface Crossing {
  readonly a: XY;
  readonly b: XY;
  readonly width: number;
  readonly tlsId: string;
}

export function crossingsOf(geometry: Geometry): Crossing[] {
  const junctions = signalisedJunctions(geometry);
  return geometry.crossings.flatMap((crossing) => {
    const [a = [0, 0] as XY, b = [0, 0] as XY] = crossing.shape.map(xy);
    const middle = mean([a, b]);
    const nearest = [...junctions].sort(
      (p, q) => length(sub(p.centre, middle)) - length(sub(q.centre, middle)),
    )[0];
    return nearest ? [{ a, b, width: crossing.width, tlsId: nearest.id }] : [];
  });
}

export interface WalkState {
  /** Sim time the current group set off; null when nobody is crossing. */
  readonly since: number | null;
  readonly walkers: number;
  /** Whether this WALK green has already sent its group. */
  readonly served: boolean;
  /** Most seen waiting since the last group left. */
  readonly queued: number;
}

export const NOBODY: WalkState = { since: null, walkers: 0, served: false, queued: 0 };

export interface WalkInput {
  readonly t: number;
  readonly walkGreen: boolean;
  readonly waiting: number;
  readonly crossingLength: number;
}

export const walkProgress = (state: WalkState, t: number, crossingLength: number): number =>
  state.since === null ? 0 : Math.min(1, ((t - state.since) * WALK_SPEED) / crossingLength);

export function stepWalk(state: WalkState, input: WalkInput): WalkState {
  const { t, walkGreen, waiting, crossingLength } = input;
  let next = state;
  if (next.since !== null && walkProgress(next, t, crossingLength) >= 1) {
    next = { ...next, since: null, walkers: 0 };
  }
  if (!walkGreen) {
    return { ...next, served: false, queued: Math.max(next.queued, waiting) };
  }
  if (next.served) return next;
  const walkers = Math.min(MAX_PEDESTRIANS, Math.max(next.queued, waiting));
  return { since: walkers ? t : null, walkers, served: true, queued: 0 };
}

/**
 * Write x, y and SUMO heading of every figure into `out`; returns how many. Waiting figures stand
 * beyond both ends of the crossing, walking ones are `progress` of the way across.
 */
export function writePedestrians(
  crossing: Crossing,
  waiting: number,
  walkers: number,
  progress: number,
  out: Float32Array,
): number {
  const along = unit(sub(crossing.b, crossing.a));
  const side = leftOf(along);
  const total = length(sub(crossing.b, crossing.a));
  let count = 0;
  const put = (point: XY, forward: XY) => {
    if (count * 3 >= out.length) return;
    out[count * 3] = point[0];
    out[count * 3 + 1] = point[1];
    out[count * 3 + 2] = (Math.atan2(forward[0], forward[1]) * 180) / Math.PI;
    count += 1;
  };
  // a place within the crossing width, and further rows further back
  const lane = (i: number) => ((i % 4) - 1.5) * (crossing.width / 5);
  for (let i = 0; i < walkers; i += 1) {
    const fromA = i % 2 === 0;
    const forward = fromA ? along : scale(along, -1);
    const start = fromA ? crossing.a : crossing.b;
    const done = Math.max(0, Math.min(1, progress - Math.floor(i / 8) * 0.08)) * total;
    put(add(add(start, scale(forward, done)), scale(side, lane(i >> 1))), forward);
  }
  for (let i = 0; i < Math.min(waiting, MAX_PEDESTRIANS); i += 1) {
    const fromA = i % 2 === 0;
    const back = 0.9 + Math.floor((i >> 1) / 4) * 0.7;
    const base = fromA ? add(crossing.a, scale(along, -back)) : add(crossing.b, scale(along, back));
    put(add(base, scale(side, lane(i >> 1))), fromA ? along : scale(along, -1));
  }
  return count;
}
