/** The 3D view's one label per demand surge, and where weather is drawn. */
import { render } from '@testing-library/react';
import { vi } from 'vitest';

import type { Incident } from '@/api/types';
import { currentIncidents, type CurrentIncident } from '@/live/incidents';
import { Beacons } from '@/three/components/Beacons';
import { Incidents } from '@/three/components/Incidents';
import { createBeacon } from '@/three/frameState';
import { daylight, lighting } from '@/three/scene/daylight';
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
  it('puts no marker or text on a demand surge', () => {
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
    expect(drawn).toEqual([]);
    quiet.mockRestore();
  });
});

const period = (kind: 'RAIN' | 'SMOG', radius: number | null) => ({
  kind,
  start_sec: 100,
  end_sec: 200,
  edge: 'wb_e_j3',
  radius_m: radius,
});

describe('weather areas', () => {
  it('covers its area only while it lasts', () => {
    expect(weatherAreas(town, [period('RAIN', 70)], 150)[0]).toMatchObject({
      kind: 'rain',
      radius: 70,
    });
    expect(weatherAreas(town, [period('SMOG', null)], 150)[0]?.radius).toBeGreaterThan(400);
    expect(weatherAreas(town, [period('RAIN', 70)], 99)).toEqual([]);
    expect(weatherAreas(town, [period('RAIN', 70)], 200)).toEqual([]);
  });

  it('is never listed as an incident', () => {
    const rows = ['RAIN', 'LOCAL_RAIN', 'SMOG', 'BREAKDOWN'].map((type, id) => ({
      id,
      type,
      target_edge_id: 'wb_e_j3',
      applied_at: 5,
      cleared_at: null,
      rejected_reason: null,
      lane_index: null,
      severity: 80,
    }));
    const listed = currentIncidents(rows as unknown as Incident[], {});
    expect(listed.map((i) => i.type)).toEqual(['BREAKDOWN']);
  });
});

describe('time of day', () => {
  it('uses night lighting at 21:00 and day lighting at 12:00', () => {
    const night = lighting(daylight(21 * 60));
    const day = lighting(daylight(12 * 60));
    expect(night).toMatchObject({ lampsOn: true, sky: '#27406f', zenith: '#070d22' });
    expect(day).toMatchObject({ lampsOn: false, sky: '#bfd9ef' });
    expect(night.sun).toBeLessThan(day.sun);
    expect(daylight(18.5 * 60)).toBeCloseTo(0.5);
    expect(daylight(6.5 * 60)).toBeCloseTo(0.5);
    expect(daylight(3 * 60)).toBe(0);
  });
});
