/** Signal mounts, incident props and pre-emption, on the real synchro_town geometry. */
import type { CurrentIncident } from '@/live/incidents';
import { PREEMPT_MARK, preemptedJunctions } from '@/live/preemption';
import type { LiveDecision } from '@/live/state';
import { headStage } from '@/map/palette';
import { incidentProps } from '@/three/scene/incidents';
import { pointLineDistance } from '@/three/scene/planar';
import { roadModel, onRoad } from '@/three/scene/roadModel';
import { signalMounts } from '@/three/scene/signals';

import { realGeometry } from './networks';

const town = realGeometry('synchro_town');
const model = roadModel(town);

describe('signal mounts', () => {
  const mounts = signalMounts(town);

  it('has one per head, with vehicle poles at the left kerb and off the road', () => {
    expect(mounts).toHaveLength(town.tls.reduce((n, t) => n + t.heads.length, 0));
    for (const mount of mounts.filter((m) => !m.pedestrian)) {
      const left =
        (mount.pole[0] - mount.head[0]) * -mount.forward[1] +
        (mount.pole[1] - mount.head[1]) * mount.forward[0];
      expect(left).toBeGreaterThan(1);
    }
    const eastbound = mounts.find((m) => m.tlsId === 'J2' && m.approach === 'W');
    expect(eastbound?.pole[1]).toBeGreaterThan(eastbound?.head[1] ?? 0); // north = left
    expect(mounts.filter((m) => !m.pedestrian && onRoad(model, m.pole))).toEqual([]);
  });

  it('shows the stage to the approaches of the active phase only', () => {
    const tls = town.tls.find((t) => t.id === 'J2');
    if (!tls) throw new Error('J2');
    const walk = { phase: 'WALK', stage: 'G', elapsed: 1 } as const;
    expect(headStage(tls, 'P', walk)).toBe('G');
    expect(headStage(tls, 'E', walk)).toBe('R');
    expect(headStage(tls, 'E', undefined)).toBeNull();
  });
});

const incident = (type: string, extra: Partial<CurrentIncident> = {}): CurrentIncident => ({
  id: 1,
  type,
  edge: 'eb_p2_j2',
  state: 'active',
  ...extra,
});

describe('incident props', () => {
  const lanes = model.edges.get('eb_p2_j2') ?? [];

  it('lines cones along the closed lane only', () => {
    const props = incidentProps(town, [incident('LANE_CLOSURE', { lane: 1 })]);
    expect(props.cones.length).toBeGreaterThan(3);
    expect(props.barriers).toHaveLength(1);
    for (const cone of props.cones) {
      expect(pointLineDistance(cone.at, lanes[1]?.line ?? [])).toBeLessThan(0.1);
    }
  });

  it('closes off one stretch of one lane for road works', () => {
    const props = incidentProps(town, [incident('ROAD_WORKS')]);
    expect(props.barriers).toHaveLength(2);
  });

  it('posts the speed limit beside the road and marks a surge', () => {
    const speed = incidentProps(town, [incident('SPEED_RESTRICTION', { severity: 20 })]);
    expect(speed.speedSigns.map((s) => s.kmh)).toEqual([20, 20]);
    expect(onRoad(model, speed.speedSigns[0]?.at ?? [0, 0])).toBe(false);
    const surge = incidentProps(town, [incident('DEMAND_SURGE', { severity: 3 })]);
    expect(surge.surges.length).toBeGreaterThan(0); // the road's lanes, to be tinted
  });

  it('shows nothing for pending or unknown incidents', () => {
    const props = incidentProps(town, [
      incident('LANE_CLOSURE', { state: 'pending' }),
      incident('ROAD_WORKS', { edge: 'nowhere' }),
      incident('EMERGENCY_VEHICLE'),
    ]);
    expect(Object.values(props).flat()).toEqual([]);
  });
});

describe('pre-emption', () => {
  const decision = (tls: string, t: number, reason: string, seq: number): LiveDecision => ({
    type: 'decision',
    t,
    junction: tls,
    tls_id: tls,
    action: 'EXTEND',
    to: 'E–W',
    reason,
    seq,
  });
  const held = `${PREEMPT_MARK}: pre-empted for ambulance on Arm W; holding green`;

  it('follows the latest decision of each junction', () => {
    const decisions = [
      decision('J2', 105, 'SWITCH: back to normal', 3),
      decision('J3', 104, held, 2),
      decision('J2', 100, held, 1),
      decision('J1', 60, held, 0),
    ];
    expect(preemptedJunctions(decisions, 106)).toEqual(['J3']);
    expect(preemptedJunctions(decisions, 200)).toEqual([]);
  });
});
