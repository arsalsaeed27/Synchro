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
    const askew = vehicle.type === 'wreck' ? (vehicle.id.endsWith('1') ? 25 : -25) : 0;
    ctx.rotate(((vehicle.angle + askew) * Math.PI) / 180);
    ctx.fillStyle = vehicleColour(vehicle, mode);
    // the position is the middle of the front bumper: the body extends behind it
    ctx.fillRect((-width * grow) / 2, 0, width * grow, length * grow);
    ctx.restore();
    if (vehicle.type === 'breakdown' || vehicle.type === 'wreck') {
      ctx.beginPath();
      ctx.arc(x, y, Math.max(5, 9 / scale), 0, 2 * Math.PI);
      ctx.lineWidth = Math.max(1, 2 / scale);
      ctx.strokeStyle = vehicleColour(vehicle, mode);
      ctx.stroke();
    }
    if (vehicle.type === 'ambulance') {
      ctx.beginPath();
      ctx.arc(x, y, Math.max(8, 14 / scale), 0, 2 * Math.PI);
      ctx.lineWidth = Math.max(1.5, 3 / scale);
      ctx.strokeStyle = Math.floor(now / 300) % 2 === 0 ? '#F85149' : '#79C0FF';
      ctx.stroke();
    }
  }
}

export interface MapMarker {
  /** SUMO coordinates. */
  readonly x: number;
  readonly y: number;
  /** Empty for a place highlight. */
  readonly label: string;
  readonly selected: boolean;
}

/** Pulsing rings with labels, sized in screen pixels so they show at any zoom. */
export function drawMarkers(
  ctx: CanvasRenderingContext2D,
  geometry: Geometry,
  markers: readonly MapMarker[],
  scale: number,
  now: number,
): void {
  const project = projector(geometry.bounds);
  const px = 1 / scale;
  const pulse = (Math.sin(now / 220) + 1) / 2;
  for (const marker of markers) {
    const [x, y] = project(marker.x, marker.y);
    const radius = ((marker.selected ? 20 : 13) + 5 * pulse) * px;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    if (marker.selected) {
      ctx.fillStyle = 'rgba(242,169,59,0.22)';
      ctx.fill();
    }
    ctx.lineWidth = (marker.selected ? 3.5 : 2) * px;
    ctx.strokeStyle = '#F2A93B';
    ctx.stroke();
    if (!marker.label) continue;
    ctx.font = `600 ${12 * px}px Inter, sans-serif`;
    const width = ctx.measureText(marker.label).width + 10 * px;
    const top = y - radius - 20 * px;
    ctx.fillStyle = 'rgba(14,17,22,0.88)';
    ctx.fillRect(x - width / 2, top, width, 17 * px);
    ctx.fillStyle = marker.selected ? '#F2A93B' : '#E6EDF3';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(marker.label, x, top + 8.5 * px);
  }
}
