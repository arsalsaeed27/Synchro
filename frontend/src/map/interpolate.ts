/** Smooth motion between the two newest snapshots (drawn one snapshot behind). 2D and 3D share it. */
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

/** Where one vehicle is drawn. A renderer keeps one and reuses it for every vehicle. */
export interface MutablePose {
  x: number;
  y: number;
  angle: number;
}

/** How far between the previous and the current snapshot the screen is. */
export interface Blend {
  readonly before: ReadonlyMap<string, Vehicle> | null;
  readonly alpha: number;
}

export function blendAt(previous: Frame | null, current: Frame, now: number): Blend {
  const interval = previous ? current.receivedAt - previous.receivedAt : 0;
  if (!previous || interval <= 0 || interval > MAX_INTERVAL_MS) return { before: null, alpha: 1 };
  const alpha = Math.min(1, Math.max(0, (now - current.receivedAt) / interval));
  return { before: byId(previous), alpha };
}

/** Write the drawn pose of `vehicle` into `out` (no allocation). */
export function poseInto(out: MutablePose, vehicle: Vehicle, { before, alpha }: Blend): void {
  const old = before?.get(vehicle.id);
  // new vehicles appear where they are; those that left are dropped with the new frame
  if (!old || Math.hypot(vehicle.x - old.x, vehicle.y - old.y) > MAX_STEP_M) {
    out.x = vehicle.x;
    out.y = vehicle.y;
    out.angle = vehicle.angle;
    return;
  }
  out.x = old.x + (vehicle.x - old.x) * alpha;
  out.y = old.y + (vehicle.y - old.y) * alpha;
  out.angle = lerpAngle(old.angle, vehicle.angle, alpha);
}

/** Every vehicle at wall-clock time `now` (ms), as new objects (the 2D view). */
export function interpolate(
  previous: Frame | null,
  current: Frame,
  now: number,
): readonly Vehicle[] {
  const blend = blendAt(previous, current, now);
  if (!blend.before) return current.snapshot.vehicles;
  return current.snapshot.vehicles.map((vehicle) => {
    const posed = { ...vehicle };
    poseInto(posed, vehicle, blend);
    return posed;
  });
}
