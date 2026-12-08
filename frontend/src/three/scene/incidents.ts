/** What is put on the road for each current incident. Pure: positions only. */
import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import type { XY } from '@/map/geometry';

import { add, frameAt, leftOf, scale } from './planar';
import { roadModel, type RoadLane } from './roadModel';

export interface Placed {
  readonly at: XY;
  readonly direction: XY;
}

export interface IncidentProps {
  readonly cones: readonly Placed[];
  readonly barriers: readonly Placed[];
  readonly speedSigns: readonly (Placed & { readonly kmh: number })[];
  readonly surges: readonly (Placed & { readonly label: string })[];
}

const CONE_SPACING = 6;
const MAX_CONES = 60;

function spot(lane: RoadLane, distance: number, offset = 0): Placed {
  const { point, direction } = frameAt(lane.line, distance);
  return { at: add(point, scale(leftOf(direction), offset)), direction };
}

function conesAlong(lane: RoadLane): Placed[] {
  const cones: Placed[] = [];
  for (let s = 2; s < lane.length - 2 && cones.length < MAX_CONES; s += CONE_SPACING) {
    cones.push(spot(lane, s));
  }
  return cones;
}

export function incidentProps(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
): IncidentProps {
  const { edges } = roadModel(geometry);
  const cones: Placed[] = [];
  const barriers: Placed[] = [];
  const speedSigns: (Placed & { kmh: number })[] = [];
  const surges: (Placed & { label: string })[] = [];
  for (const incident of incidents) {
    const lanes = edges.get(incident.edge);
    const kerb = lanes?.[0];
    if (incident.state !== 'active' || !lanes || !kerb) continue;
    switch (incident.type) {
      case 'LANE_CLOSURE': {
        const closed = lanes.find((l) => l.index === incident.lane) ?? kerb;
        cones.push(...conesAlong(closed));
        barriers.push(spot(closed, 4));
        break;
      }
      case 'ROAD_BLOCKAGE':
        for (const lane of lanes) {
          barriers.push(spot(lane, 4), spot(lane, Math.max(4, lane.length / 2)));
          cones.push(...conesAlong(lane).slice(0, 20));
        }
        break;
      case 'SPEED_RESTRICTION':
        for (const at of [3, kerb.length / 2]) {
          speedSigns.push({
            ...spot(kerb, at, kerb.width / 2 + 0.8),
            kmh: incident.severity ?? 10,
          });
        }
        break;
      case 'DEMAND_SURGE':
        surges.push({
          ...spot(kerb, Math.min(25, kerb.length / 3)),
          label: `DEMAND SURGE ×${incident.severity ?? 2.5}`,
        });
        break;
      case 'BREAKDOWN':
      case 'ACCIDENT': {
        // warning cones behind the stalled vehicles, which the stream itself draws
        const hit = lanes.find((l) => l.index === incident.lane) ?? kerb;
        const front = (hit.length * 2) / 3;
        for (const back of [17, 21]) if (front > back) cones.push(spot(hit, front - back));
        break;
      }
      default:
        break; // an ambulance is a vehicle of its own
    }
  }
  return { cones, barriers, speedSigns, surges };
}
