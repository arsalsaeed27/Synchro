/** The ambulance as the live stream last reported it. */
import type { Frame } from '@/live/state';

import type { Ambulance } from './incidentLocation';

export function ambulanceIn(frame: Frame | null): Ambulance | null {
  const vehicle = frame?.snapshot.vehicles.find((v) => v.type === 'ambulance');
  return vehicle ? { x: vehicle.x, y: vehicle.y, angle: vehicle.angle } : null;
}
