/** Per-frame drawing on the raw 2D context: one pass, no React nodes per vehicle. */
import type { Geometry } from '@/api/types';
import type { Signal, Vehicle } from '@/live/messages';

import { projector } from './geometry';
import { VEHICLE_SIZE, headColour, vehicleColour, type ColourMode } from './palette';

/** Vehicles are never drawn narrower than this many screen pixels. */
const MIN_WIDTH_PX = 2.5;

export function drawSignals(
  ctx: CanvasRenderingContext2D,
  geometry: Geometry,
  signals: Readonly<Record<string, Signal>>,
  scale: number,
): void {
  const project = projector(geometry.bounds);
  const radius = Math.max(1.8, 4 / scale);
  for (const tls of geometry.tls) {
    for (const head of tls.heads) {
      const [x, y] = project(head.x, head.y);
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, 2 * Math.PI);
      ctx.fillStyle = headColour(tls, head.approach, signals[tls.id]);
      ctx.fill();
    }
  }
}

export function drawVehicles(
  ctx: CanvasRenderingContext2D,
  geometry: Geometry,
  vehicles: readonly Vehicle[],
  mode: ColourMode,
  scale: number,
  now: number,
): void {
  const project = projector(geometry.bounds);
  for (const vehicle of vehicles) {
    const [length, width] = VEHICLE_SIZE[vehicle.type] ?? [4.5, 1.8];
    const grow = Math.max(1, MIN_WIDTH_PX / (width * scale));
    const [x, y] = project(vehicle.x, vehicle.y);
    ctx.save();
    ctx.translate(x, y);
    // SUMO angles are clockwise from north, as is canvas rotation of a shape pointing up
    ctx.rotate((vehicle.angle * Math.PI) / 180);
    ctx.fillStyle = vehicleColour(vehicle, mode);
    // the position is the middle of the front bumper: the body extends behind it
    ctx.fillRect((-width * grow) / 2, 0, width * grow, length * grow);
    ctx.restore();
    if (vehicle.type === 'ambulance') {
      ctx.beginPath();
      ctx.arc(x, y, Math.max(8, 14 / scale), 0, 2 * Math.PI);
      ctx.lineWidth = Math.max(1.5, 3 / scale);
      ctx.strokeStyle = Math.floor(now / 300) % 2 === 0 ? '#F85149' : '#79C0FF';
      ctx.stroke();
    }
  }
}
