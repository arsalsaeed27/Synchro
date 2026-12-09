import {
  checkScenario,
  emptyDraft,
  mixIsValid,
  mixTotal,
  type ScenarioDraft,
} from '@/lib/scenarioForm';
import { scenarioCopy } from '@/lib/scenarioCopy';
import { checkIncident, newIncident, toInteger, type IncidentDraft } from '@/lib/validation';
import { roads } from '@/map/geometry';

import { geometry, scenario } from './fixtures';

const ROADS = roads(geometry);
const good: ScenarioDraft = { ...emptyDraft, name: 'Evening', networkId: 2 };
const errorsOf = (change: Partial<ScenarioDraft>) =>
  checkScenario({ ...good, ...change }, ROADS).errors;

const incident = (change: Partial<IncidentDraft>): IncidentDraft => ({
  ...newIncident(),
  edge: 'eb',
  lane: '0',
  duration: '60',
  ...change,
});

describe('vehicle mix', () => {
  it('accepts exactly 100 % and shows the total', () => {
    expect(mixTotal(good.mix)).toBe(100);
    expect(mixIsValid(good.mix)).toBe(true);
  });

  it.each([
    [{ car: 99 }, false],
    [{ car: 101 }, false],
    [{ car: 99.95 }, true], // within the backend tolerance of 0.001
    [{ car: 50, truck: 50 }, true],
    [{ car: 110, truck: -10 }, false],
  ])('%o is valid: %s', (mix, valid) => {
    expect(mixIsValid(mix)).toBe(valid);
  });

  it('blocks the request', () => {
    const check = checkScenario({ ...good, mix: { car: 90 } }, ROADS);
    expect(check.value).toBeNull();
    expect(check.errors.mix).toContain('90 %');
  });
});

describe('scenario limits', () => {
  it.each([
    ['59', false],
    ['60', true],
    ['7200', true],
    ['7201', false],
    ['900.5', false],
    ['', false],
  ])('duration "%s" is accepted: %s', (duration, ok) => {
    expect(errorsOf({ duration }).duration === undefined).toBe(ok);
  });

  it.each([
    ['0', true],
    ['2147483647', true],
    ['2147483648', false],
    ['-1', false],
  ])('seed "%s" is accepted: %s', (seed, ok) => {
    expect(errorsOf({ seed }).seed === undefined).toBe(ok);
  });

  it('needs a name and a network', () => {
    expect(errorsOf({ name: '  ' }).name).toBeDefined();
    expect(errorsOf({ name: 'x'.repeat(121) }).name).toBeDefined();
    expect(errorsOf({ networkId: null }).networkId).toBeDefined();
  });

  it('produces the request body, converting percent to shares', () => {
    expect(checkScenario(good, ROADS).value).toMatchObject({
      name: 'Evening',
      network_id: 2,
      duration_sec: 3600,
      random_seed: 2026,
      vehicle_mix: { car: 0.55, motorcycle: 0.3 },
      incidents: [],
    });
  });

  it('converts text strictly', () => {
    expect(toInteger(' 12 ')).toBe(12);
    for (const text of ['12abc', '1.5', '', '1e3']) expect(toInteger(text)).toBeNull();
  });
});

describe('incidents (all five types)', () => {
  it.each([
    ['LANE_CLOSURE', { lane: '1' }, { lane_index: 1 }],
    ['ROAD_WORKS', { lane: '0', severity: '60' }, { lane_index: 0, severity: 60 }],
    ['SPEED_RESTRICTION', { severity: '20' }, { severity: 20 }],
    ['DEMAND_SURGE', { severity: '2.5' }, { severity: 2.5 }],
    ['EMERGENCY_VEHICLE', {}, {}],
  ] as const)('%s builds its body', (type, change, extra) => {
    const check = checkIncident(incident({ type, ...change }), 900, ROADS);
    expect(check.errors).toEqual({});
    expect(check.value).toEqual({
      type,
      target_edge_id: 'eb',
      start_at_sec: 0,
      duration_sec: 60,
      ...extra,
    });
  });

  it.each([
    ['DEMAND_SURGE', '1', false],
    ['DEMAND_SURGE', '1.01', true],
    ['DEMAND_SURGE', '10', true],
    ['DEMAND_SURGE', '10.5', false],
    ['SPEED_RESTRICTION', '4.9', false],
    ['SPEED_RESTRICTION', '5', true],
    ['SPEED_RESTRICTION', '50', true],
    ['SPEED_RESTRICTION', '51', false],
  ] as const)('%s severity %s is accepted: %s', (type, severity, ok) => {
    const check = checkIncident(incident({ type, severity }), 900, ROADS);
    expect(check.errors.severity === undefined).toBe(ok);
  });

  it.each([
    [{ duration: '9' }, 'duration'],
    [{ duration: '3601' }, 'duration'],
    [{ start: '900' }, 'start'],
    [{ edge: 'nowhere' }, 'edge'],
    [{ lane: '7' }, 'lane'],
  ])('rejects %o', (change, field) => {
    expect(checkIncident(incident(change), 900, ROADS).errors[field]).toBeDefined();
  });

  it('has no start time when injected live', () => {
    const check = checkIncident(incident({ start: 'junk' }), null, ROADS);
    expect(check.value?.start_at_sec).toBe(0);
  });
});

describe('scenario copy for a changed seed', () => {
  it('keeps everything else and names itself', () => {
    const copy = scenarioCopy(scenario, 7);
    expect(copy).toMatchObject({
      name: 'Rush hour (synchro_town) (seed 7)',
      random_seed: 7,
      duration_sec: 900,
    });
    expect(scenarioCopy({ ...scenario, name: 'x'.repeat(120) }, 7).name).toHaveLength(120);
    expect(copy.coordination_enabled).toBe(true); // locked on
  });
});
