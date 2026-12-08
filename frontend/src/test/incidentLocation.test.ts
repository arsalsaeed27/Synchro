import type { CurrentIncident } from '@/live/incidents';
import { locateIncident } from '@/navigation/incidentLocation';
import { viewpoint } from '@/navigation/viewpoint';
import { incidentProps } from '@/three/scene/incidents';
import { pointLineDistance } from '@/three/scene/planar';
import { roadModel } from '@/three/scene/roadModel';

import { realGeometry } from './networks';

const town = realGeometry('synchro_town');
const lanes = roadModel(town).edges.get('eb_p2_j2') ?? [];

const incident = (type: string, extra: Partial<CurrentIncident> = {}): CurrentIncident => ({
  id: 7,
  type,
  edge: 'eb_p2_j2',
  state: 'active',
  ...extra,
});

describe('locating an incident', () => {
  it.each(['LANE_CLOSURE', 'ROAD_WORKS', 'SPEED_RESTRICTION', 'DEMAND_SURGE'])(
    'puts %s on its road, near what is drawn for it',
    (type) => {
      const where = locateIncident(town, incident(type, { lane: 1 }), null);
      if (!where) throw new Error('not located');
      expect(Math.min(...lanes.map((l) => pointLineDistance(where.centre, l.line)))).toBeLessThan(
        0.1,
      );
      const props = incidentProps(town, [incident(type, { lane: 1 })]);
      const spots = [...props.cones, ...props.barriers, ...props.speedSigns].map((p) => p.at);
      // a surge tints whole lanes, so measure to the nearest point of each
      const drawn = [
        ...spots.map((at) => Math.hypot(at[0] - where.centre[0], at[1] - where.centre[1])),
        ...props.surges.map((lane) => pointLineDistance(where.centre, lane.line)),
      ];
      expect(Math.min(...drawn)).toBeLessThan(where.radius);
      expect(where.follows).toBe(false);
    },
  );

  it('goes to the closed lane of a lane closure', () => {
    const where = locateIncident(town, incident('LANE_CLOSURE', { lane: 2 }), null);
    expect(pointLineDistance(where?.centre ?? [0, 0], lanes[2]?.line ?? [])).toBeLessThan(0.1);
  });

  it('goes to the ambulance where it is now, and follows it', () => {
    const ambulance = { x: 512, y: 306, angle: 90 };
    const where = locateIncident(town, incident('EMERGENCY_VEHICLE'), ambulance);
    expect(where).toMatchObject({ centre: [512, 306], follows: true, label: 'Ambulance' });
    expect(where?.direction[0]).toBeCloseTo(1);
    expect(locateIncident(town, incident('EMERGENCY_VEHICLE'), null)).toBeNull();
  });

  it('names the road and the junction nearby', () => {
    expect(locateIncident(town, incident('ROAD_WORKS'), null)?.label).toBe(
      'Road works · Main Boulevard, School Chowk',
    );
  });

  it.each([
    ['a road the geometry does not have', incident('LANE_CLOSURE', { edge: 'nowhere' })],
    ['an incident not yet applied', incident('LANE_CLOSURE', { state: 'pending' })],
    ['an unknown type', incident('METEOR')],
    ['a type that is an object method', incident('toString')],
  ])('returns nothing for %s', (_name, bad) => {
    expect(locateIncident(town, bad, null)).toBeNull();
  });

  it('is turned into scene coordinates (x, height, -y) by the viewpoint', () => {
    const where = locateIncident(town, incident('ROAD_WORKS'), null);
    if (!where) throw new Error('not located');
    expect(viewpoint(where).target).toEqual([where.centre[0], 1, -where.centre[1]]);
  });
});
