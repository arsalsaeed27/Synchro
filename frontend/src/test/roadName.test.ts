import { describe, expect, it } from 'vitest';

import { roads } from '@/map/geometry';
import { edgeAt, roadNames } from '@/map/roadName';

import { realGeometry } from './networks';

describe('road display names', () => {
  it('names synchro_town roads by direction and junctions', () => {
    const names = roadNames(realGeometry('synchro_town'));
    expect(names.get('eb_j1_sa')).toBe(
      'Main Boulevard, eastbound, between Bazaar Chowk and School Chowk (part 1 of 4)',
    );
    expect(names.get('wb_e_j3')).toBe('Main Boulevard, westbound, approaching Mall Chowk');
    expect(names.get('j2s_out')).toBe('School Road, southbound, leaving School Chowk');
  });

  it('names murree_road roads', () => {
    const names = roadNames(realGeometry('murree_road'));
    expect(names.get('eb1_p')).toBe(
      'Murree Road, eastbound, between Committee Chowk and Chandni Chowk (part 2 of 2)',
    );
    expect(names.get('CC_n_in')).toBe('Iqbal Road, southbound, approaching Committee Chowk');
  });

  it('names demo_junction roads', () => {
    const names = roadNames(realGeometry('demo_junction'));
    expect(names.get('w_in')).toBe('Main Road, eastbound, approaching Demo Junction (part 1 of 2)');
    expect(names.get('n_out')).toBe('Side Road, northbound, leaving Demo Junction');
  });

  it.each(['synchro_town', 'murree_road', 'demo_junction'] as const)(
    'gives every %s road its own name, sorted, never the raw id',
    (network) => {
      const list = roads(realGeometry(network));
      const labels = list.map((r) => r.label);
      expect(new Set(labels).size).toBe(labels.length);
      expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b)));
      for (const road of list) expect(road.label).not.toBe(road.edge);
    },
  );

  it('falls back to a plain description without a name or end nodes', () => {
    const geometry = realGeometry('demo_junction');
    const bare = {
      ...geometry,
      edges: [],
      lanes: geometry.lanes.map((l) => ({ ...l, name: null })),
    };
    expect(roadNames(bare).get('n_out')).toMatch(/^Unnamed road, northbound/);
  });

  it('finds the road under a point', () => {
    const geometry = realGeometry('demo_junction');
    const lane = geometry.lanes.find((l) => l.edge === 'w_in');
    const [a, b] = lane?.shape ?? [];
    const middle = [((a?.[0] ?? 0) + (b?.[0] ?? 0)) / 2, ((a?.[1] ?? 0) + (b?.[1] ?? 0)) / 2];
    expect(edgeAt(geometry, [middle[0] ?? 0, middle[1] ?? 0])).toBe('w_in');
    expect(edgeAt(geometry, [-500, -500])).toBeNull();
  });
});
