import { describe, expect, it } from 'vitest';

import { starField } from '@/three/scene/stars';
import { daylight, lampLevel, lighting } from '@/three/scene/daylight';

describe('night in 3D', () => {
  it('is dark blue and never black, with ambient light and a pale moon dimmer than the sun', () => {
    const night = lighting(daylight(22 * 60));
    expect(night.sky).not.toBe('#000000');
    expect(night.zenith).not.toBe('#000000');
    expect(night.ambient).toBeGreaterThan(0.6);
    expect(night.sunColor).toBe('#a9c2ff');
    expect(night.sun).toBeLessThan(lighting(1).sun / 2);
    expect(night.stars).toBe(1);
    expect(lighting(1).stars).toBe(0); // day is unchanged
  });

  it('brings the lamps on gradually through dusk, and off through dawn', () => {
    const levels = [18, 18.25, 18.5, 18.75, 19].map((h) => lampLevel(daylight(h * 60)));
    expect(levels[0]).toBe(0);
    expect(levels[4]).toBe(1);
    for (let i = 1; i < levels.length; i += 1) {
      expect(levels[i] ?? 0).toBeGreaterThanOrEqual(levels[i - 1] ?? 0);
    }
    expect(levels.some((l) => l > 0 && l < 1)).toBe(true);
    expect(lampLevel(daylight(6.5 * 60))).toBeGreaterThan(0); // still on at dawn
    expect(lampLevel(daylight(12 * 60))).toBe(0);
  });

  it('has the same few bright stars every time, all above the horizon', () => {
    const a = starField();
    expect(starField()).toEqual(a);
    const bright = a.brightness.filter((b) => b === 1).length;
    expect(bright).toBeGreaterThan(5);
    expect(bright).toBeLessThan(a.brightness.length * 0.15);
    for (let i = 1; i < a.positions.length; i += 3) expect(a.positions[i]).toBeGreaterThan(0);
  });
});
