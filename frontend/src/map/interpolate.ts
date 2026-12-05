/** Smooth motion between the two newest snapshots (drawn one snapshot behind). */
import type { Vehicle } from '@/live/messages';
import type { Frame } from '@/live/state';

/** A longer silence than this (pause, reconnect) is not smoothed over. */
const MAX_INTERVAL_MS = 1000;
/** Farther than this between two frames (max speed) the vehicle jumps instead of cutting corners. */
const MAX_STEP_M = 60;

const index = new WeakMap<Frame, ReadonlyMap<string, Vehicle>>();

function byId(frame: Frame): ReadonlyMap<string, Vehicle> {
  let map = index.get(frame);
  if (!map) {
    map = new Map(frame.snapshot.vehicles.map((v) => [v.id, v]));
    index.set(frame, map);
  }
  return map;
}

/** Interpolate a compass angle the short way round (350° to 10° passes through north). */
export function lerpAngle(from: number, to: number, alpha: number): number {
  const turn = ((((to - from) % 360) + 540) % 360) - 180;
  return (from + turn * alpha + 360) % 360;
}

/** Where to draw each vehicle at wall-clock time `now` (ms). */
export function interpolate(
  previous: Frame | null,
  current: Frame,
  now: number,
): readonly Vehicle[] {
  const interval = previous ? current.receivedAt - previous.receivedAt : 0;
  if (!previous || interval <= 0 || interval > MAX_INTERVAL_MS) return current.snapshot.vehicles;
  const alpha = Math.min(1, Math.max(0, (now - current.receivedAt) / interval));
  const before = byId(previous);
  // vehicles that left are dropped with the new frame; new ones appear where they are
  return current.snapshot.vehicles.map((vehicle) => {
    const old = before.get(vehicle.id);
    if (!old || Math.hypot(vehicle.x - old.x, vehicle.y - old.y) > MAX_STEP_M) return vehicle;
    return {
      ...vehicle,
      x: old.x + (vehicle.x - old.x) * alpha,
      y: old.y + (vehicle.y - old.y) * alpha,
      angle: lerpAngle(old.angle, vehicle.angle, alpha),
    };
  });
}
