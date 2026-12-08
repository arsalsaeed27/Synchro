import { describe, expect, it } from 'vitest';

import type { CurrentIncident } from '@/live/incidents';
import { incidentProps } from '@/three/scene/incidents';
import { roadModel } from '@/three/scene/roadModel';

import { realGeometry } from './networks';

const town = realGeometry('synchro_town');
const works = (state: 'active' | 'pending'): CurrentIncident => ({
  id: 1,
  type: 'ROAD_WORKS',
  edge: 'wb_e_j3',
  state,
  lane: 0,
  severity: 60,
});

describe('road works in 3D', () => {
  it('puts orange and white cones, barriers and broken surface on one lane', () => {
    const props = incidentProps(town, [works('active')]);
    expect(props.cones.length).toBeGreaterThan(8);
    expect(props.whiteCones.length).toBeGreaterThan(8);
    expect(props.rubble.length).toBeGreaterThan(5);
    expect(props.barriers).toHaveLength(2);
    expect(props.surges).toEqual([]); // no text on the works
    const lanes = roadModel(town).edges.get('wb_e_j3');
    const open = lanes?.find((l) => l.index === 1)?.line[0]?.[1] ?? 0;
    for (const cone of props.cones) expect(Math.abs(cone.at[1] - open)).toBeGreaterThan(1.4);
  });

  it('is gone when the works are over', () => {
    const props = incidentProps(town, []);
    expect([...props.cones, ...props.whiteCones, ...props.rubble, ...props.barriers]).toEqual([]);
  });
});
