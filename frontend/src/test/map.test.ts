import { currentIncidents } from '@/live/incidents';
import type { Frame } from '@/live/state';
import { fit, projector, roads, slice } from '@/map/geometry';
import { interpolate, lerpAngle } from '@/map/interpolate';
import { COLOURS, headColour, vehicleColour } from '@/map/palette';

import { geometry } from './fixtures';

const car = (x: number, y: number, angle = 90) => ({
  id: 'v',
  x,
  y,
  angle,
  type: 'car',
  speed: 10,
  braking: false,
});

const frame = (receivedAt: number, x: number): Frame => ({
  receivedAt,
  snapshot: {
    type: 'snapshot',
    t: receivedAt,
    vehicles: [car(x, 0)],
    signals: {},
    queues: {},
    kpis: { avg_wait: 0, queued: 0, throughput_vph: 0, vehicles: 1 },
  },
});

describe('top-down projection', () => {
  const project = projector([10, 20, 110, 220]);

  it('flips y so that north is up, without mirroring east and west', () => {
    expect(project(10, 220)).toEqual([0, 0]); // north-west corner is top left
    expect(project(110, 20)).toEqual([100, 200]);
  });

  it('keeps left-hand traffic on the left', () => {
    // eastbound traffic drives on the northern half of its road: it must be drawn ABOVE the
    // westbound lane, which is on the left of a driver heading east on the screen
    const [, eastbound] = project(50, 102);
    const [, westbound] = project(50, 98);
    expect(eastbound).toBeLessThan(westbound);
  });

  it('fits the network inside the viewport', () => {
    expect(fit([0, 0, 200, 100], 432, 232)).toEqual({ scale: 2, x: 16, y: 16 });
  });

  it('cuts the part of a lane that a stop covers', () => {
    expect(
      slice(
        [
          [0, 0],
          [10, 0],
          [10, 10],
        ],
        5,
        15,
      ),
    ).toEqual([
      [5, 0],
      [10, 0],
      [10, 5],
    ]);
  });

  it('offers only roads with car lanes', () => {
    expect(roads(geometry)).toEqual([
      { edge: 'eb', name: 'Main Boulevard', label: 'Main Boulevard, eastbound', carLanes: [0, 1] },
    ]);
  });
});

describe('interpolation', () => {
  it('moves a vehicle between two snapshots', () => {
    const [vehicle] = interpolate(frame(1000, 0), frame(1100, 10), 1150);
    expect(vehicle?.x).toBeCloseTo(5);
  });

  it.each([
    ['after a long silence', 5000, 10],
    ['over a jump', 1100, 500],
  ])('does not smooth %s', (_name, at, x) => {
    const [vehicle] = interpolate(frame(1000, 0), frame(at, x), at + 50);
    expect(vehicle?.x).toBe(x);
  });

  it('turns the short way through north', () => {
    expect(lerpAngle(350, 10, 0.5)).toBe(0);
    expect(lerpAngle(10, 350, 0.25)).toBe(5);
  });
});

describe('colours', () => {
  const tls = geometry.tls[0];
  if (!tls) throw new Error('fixture');

  it('lights a head green only when its approach has the phase', () => {
    const signal = { phase: 'E–W', stage: 'G', elapsed: 1 } as const;
    expect(headColour(tls, 'E', signal)).toBe(COLOURS.good);
    expect(headColour(tls, 'N', signal)).toBe(COLOURS.bad);
    expect(headColour(tls, 'E', undefined)).toBe(COLOURS.marking);
  });

  it('colours by speed and keeps the ambulance white', () => {
    expect(vehicleColour({ ...car(0, 0), speed: 0 }, 'speed')).toBe(COLOURS.bad);
    expect(vehicleColour({ ...car(0, 0), type: 'ambulance', speed: 0 }, 'speed')).toBe('#FFFFFF');
  });
});

describe('current incidents', () => {
  const row = {
    id: 1,
    run_id: 3,
    type: 'LANE_CLOSURE',
    target_edge_id: 'eb',
    start_at_sec: 0,
    duration_sec: 60,
    severity: 1,
    lane_index: 0,
    applied_at: null,
    cleared_at: null,
    rejected_reason: null,
    automatic: false,
  } as const;

  it('trusts the stream over an older database row', () => {
    expect(currentIncidents([row], {})).toMatchObject([{ id: 1, state: 'pending' }]);
    expect(currentIncidents([row], { 1: { id: 1, state: 'applied', t: 1 } })).toMatchObject([
      { state: 'active', edge: 'eb' },
    ]);
    expect(currentIncidents([row], { 1: { id: 1, state: 'cleared', t: 2 } })).toEqual([]);
  });
});
