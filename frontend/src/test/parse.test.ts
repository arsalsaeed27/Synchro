import { parseMessage } from '@/live/parse';

import { raw } from './messages';

const parse = (value: unknown) => parseMessage(JSON.stringify(value));

describe('stream message parser', () => {
  it.each(Object.entries(raw))('accepts a real %s message', (_name, message) => {
    expect(parse(message)).toMatchObject({ ok: true, message: { type: message.type } });
  });

  it('turns the compact vehicle array into a named object', () => {
    const result = parse(raw.snapshot);
    expect(result.ok && result.message.type === 'snapshot' && result.message.vehicles[0]).toEqual({
      id: 'veh00001',
      x: 1263.67,
      y: 294.2,
      angle: 270,
      type: 'motorcycle',
      speed: 11.46,
      braking: false,
    });
  });

  it('leaves out the fields a rejected incident does not have', () => {
    const result = parse(raw.rejected);
    expect(result.ok && result.message).not.toHaveProperty('edge');
  });

  it.each([
    ['not JSON', '{"type":'],
    ['not an object', '[1,2]'],
    ['no type', '{"t":1}'],
    ['a string where a number belongs', JSON.stringify({ ...raw.status, t: '0' })],
    ['an unknown status', JSON.stringify({ ...raw.status, status: 'EXPLODED' })],
    ['a short vehicle', JSON.stringify({ ...raw.snapshot, vehicles: [['a', 1]] })],
    ['a bad signal stage', JSON.stringify({ ...raw.snapshot, signals: { J1: { phase: 'x' } } })],
    ['a missing summary', '{"type":"run_end","status":"COMPLETED"}'],
  ])('refuses %s without throwing', (_name, text) => {
    expect(parseMessage(text)).toMatchObject({ ok: false, reason: 'invalid' });
  });

  it.each(['telemetry', 'toString', '__proto__'])('reports the unknown type %s', (type) => {
    expect(parse({ type })).toMatchObject({ ok: false, reason: 'unknown' });
  });
});
