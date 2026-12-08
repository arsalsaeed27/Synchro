/** The 3D view's one label per demand surge, and where weather is drawn. */
import { render } from '@testing-library/react';
import { vi } from 'vitest';

import type { CurrentIncident } from '@/live/incidents';
import { Beacons } from '@/three/components/Beacons';
import { Incidents } from '@/three/components/Incidents';
import { createBeacon } from '@/three/frameState';
import { weatherAreas } from '@/three/scene/weather';

import { realGeometry } from './networks';

const drawn: string[] = [];

// no WebGL in tests: the scene elements mount as plain DOM, and every text drawn is recorded
vi.mock('@react-three/fiber', () => ({ useFrame: () => undefined }));
vi.mock('@/three/textures', async (original) => {
  const record = (text: string) => {
    drawn.push(text);
    return { dispose: () => undefined, texture: { dispose: () => undefined }, aspect: 1 };
  };
  return {
    ...(await original<object>()),
    textTexture: record,
    speedSignTexture: () => record('speed'),
  };
});

const town = realGeometry('synchro_town');
const incident = (type: string, edge = 'wb_e_j3', severity = 2.5): CurrentIncident => ({
  id: 1,
  type,
  edge,
  state: 'active',
  severity,
});

describe('3D incident labels', () => {
  it('labels a demand surge exactly once', () => {
    drawn.length = 0;
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const surge = [incident('DEMAND_SURGE')];
    const ambulance = createBeacon();
    render(
      <>
        <Incidents geometry={town} incidents={surge} ambulance={ambulance} />
        <Beacons geometry={town} incidents={surge} ambulance={ambulance} />
      </>,
    );
    expect(drawn).toEqual(['DEMAND SURGE ×2.5']);
    quiet.mockRestore();
  });
});

describe('weather areas', () => {
  it('is local around its road, everywhere for whole-run rain, and nothing when clear', () => {
    const [local] = weatherAreas(town, [incident('LOCAL_RAIN', 'wb_e_j3', 70)]);
    expect(local).toMatchObject({ kind: 'rain', radius: 70 });
    const [smog] = weatherAreas(town, [incident('SMOG', 'wb_e_j3', 90)]);
    expect(smog?.kind).toBe('smog');
    const [whole] = weatherAreas(town, [incident('RAIN', 'eb_w_p1', 1)]);
    expect(whole?.radius).toBeGreaterThan(400);
    expect(weatherAreas(town, [incident('BREAKDOWN')])).toEqual([]);
  });
});
