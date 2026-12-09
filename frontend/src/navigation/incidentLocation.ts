/** Where on the network an incident is, so that a camera can go there. Pure. */
import type { Geometry, IncidentType } from '@/api/types';
import { incidentLabel } from '@/lib/format';
import type { CurrentIncident } from '@/live/incidents';
import type { XY } from '@/map/geometry';
import { signalisedJunctions } from '@/three/cameraPresets';
import { frameAt, length, sub } from '@/three/scene/planar';
import { roadModel, type RoadLane } from '@/three/scene/roadModel';

export interface IncidentLocation {
  readonly id: number;
  readonly centre: XY;
  readonly direction: XY;
  readonly radius: number;
  /** "Lane closure · Main Boulevard, School Chowk". */
  readonly label: string;
  /** The ambulance moves: cameras follow it instead of going to a fixed point. */
  readonly follows: boolean;
}

export interface Ambulance {
  readonly x: number;
  readonly y: number;
  /** SUMO degrees clockwise from north. */
  readonly angle: number;
}

interface Spot {
  readonly centre: XY;
  readonly direction: XY;
  readonly radius: number;
}

interface Context {
  readonly incident: CurrentIncident;
  readonly lanes: readonly RoadLane[];
  readonly ambulance: Ambulance | null;
}

/** A point `distance` along a lane (never past its middle on short roads). */
function along(lane: RoadLane | undefined, distance: number, radius: number): Spot | null {
  if (!lane) return null;
  const { point, direction } = frameAt(lane.line, Math.min(distance, lane.length / 2));
  return { centre: point, direction, radius };
}

/** Stalled vehicles stand two thirds of the way along their lane (the backend's choice). */
function stalled(lanes: readonly RoadLane[], index: number | null | undefined): Spot | null {
  const lane = lanes.find((l) => l.index === index) ?? lanes[0];
  if (!lane) return null;
  const { point, direction } = frameAt(lane.line, (lane.length * 2) / 3);
  return { centre: point, direction, radius: 22 };
}

// SC: dispatch over an enum — a Record keyed by IncidentType: the compiler rejects the object if
// any type has no locator (Java: an EnumMap, or an exhaustive `switch` expression).
// The distances match where incidents.ts puts the cones, barriers, signs and surge marker.
const LOCATORS: Readonly<Record<IncidentType, (context: Context) => Spot | null>> = {
  LANE_CLOSURE: ({ incident, lanes }) =>
    along(lanes.find((l) => l.index === incident.lane) ?? lanes[0], 20, 24),
  ROAD_BLOCKAGE: ({ lanes }) => along(lanes[0], 22, 30),
  SPEED_RESTRICTION: ({ lanes }) => along(lanes[0], 12, 22),
  DEMAND_SURGE: ({ lanes }) => along(lanes[0], 25, 30),
  ROAD_WORKS: ({ incident, lanes }) =>
    along(lanes.find((l) => l.index === incident.lane) ?? lanes[0], Infinity, 40),
  BREAKDOWN: ({ incident, lanes }) => stalled(lanes, incident.lane),
  ACCIDENT: ({ incident, lanes }) => stalled(lanes, incident.lane),
  RAIN: () => null, // rain is everywhere: there is no spot to fly to
  LOCAL_RAIN: ({ lanes }) => along(lanes[0], Infinity, 60),
  SMOG: ({ lanes }) => along(lanes[0], Infinity, 60),
  EMERGENCY_VEHICLE: ({ ambulance }) => {
    if (!ambulance) return null;
    const radians = (ambulance.angle * Math.PI) / 180;
    return {
      centre: [ambulance.x, ambulance.y],
      direction: [Math.sin(radians), Math.cos(radians)],
      radius: 22,
    };
  },
};

const isIncidentType = (type: string): type is IncidentType => Object.hasOwn(LOCATORS, type);

const NEAR_JUNCTION_M = 70;

/**
 * Null when there is nothing to go to: an incident not yet applied, an unknown type, a road this
 * geometry does not have, or an ambulance that is not on the road.
 */
export function locateIncident(
  geometry: Geometry,
  incident: CurrentIncident,
  ambulance: Ambulance | null,
): IncidentLocation | null {
  if (incident.state !== 'active' || !isIncidentType(incident.type)) return null;
  const lanes = roadModel(geometry).edges.get(incident.edge);
  if (!lanes) return null;
  const spot = LOCATORS[incident.type]({ incident, lanes, ambulance });
  if (!spot) return null;
  const follows = incident.type === 'EMERGENCY_VEHICLE';
  const road = geometry.lanes.find((l) => l.edge === incident.edge)?.name ?? incident.edge;
  const nearest = signalisedJunctions(geometry)
    .map((j) => ({ name: j.name, distance: length(sub(j.centre, spot.centre)) }))
    .sort((a, b) => a.distance - b.distance)[0];
  const where = nearest && nearest.distance < NEAR_JUNCTION_M ? `${road}, ${nearest.name}` : road;
  return {
    id: incident.id,
    ...spot,
    follows,
    label: follows ? incidentLabel(incident.type) : `${incidentLabel(incident.type)} · ${where}`,
  };
}
