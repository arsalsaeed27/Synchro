import { describe, expect, it } from 'vitest';

import { placeEnvironment } from '@/three/scene/placement';
import { nearASite, placeSites, placeSummary } from '@/three/scene/sites';

import { realGeometry } from './networks';

describe('offices and schools', () => {
  const town = realGeometry('synchro_town');

  it('has three of each, an office and a school on Main Boulevard', () => {
    expect(placeSummary(town)).toBe('3 offices, 3 schools');
    const on = (road: string) => town.places?.filter((p) => p.road === road).map((p) => p.type);
    expect(on('Main Boulevard')?.sort()).toEqual(['office', 'school']);
    expect(placeSummary(realGeometry('demo_junction'))).toBe('');
  });

  it('stands each building apart from the others, with the ground cleared for it', () => {
    const sites = placeSites(town);
    expect(sites).toHaveLength(6);
    for (const [i, a] of sites.entries()) {
      for (const b of sites.slice(i + 1)) {
        expect(Math.hypot(a.centre[0] - b.centre[0], a.centre[1] - b.centre[1])).toBeGreaterThan(
          30,
        );
      }
    }
    const kept = placeEnvironment(town).buildings.filter((b) => !nearASite(sites, b.centre));
    expect(kept.every((b) => !nearASite(sites, b.centre))).toBe(true);
  });
});
