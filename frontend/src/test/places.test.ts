import { buildPlaces, type PlaceKind } from '@/navigation/places';

import { NETWORKS, realGeometry } from './networks';

const kinds = (name: (typeof NETWORKS)[number]) => {
  const count: Partial<Record<PlaceKind, number>> = {};
  for (const p of buildPlaces(realGeometry(name))) count[p.kind] = (count[p.kind] ?? 0) + 1;
  return count;
};

describe('places', () => {
  it('lists every feature synchro_town really has', () => {
    expect(kinds('synchro_town')).toEqual({
      overview: 1,
      junction: 4,
      school: 1,
      crossing: 1,
      stop: 2,
      service: 1,
      oneway: 1,
      uturn: 1,
      median: 1,
    });
    const labels = buildPlaces(realGeometry('synchro_town')).map((p) => p.label);
    expect(labels).toEqual(
      expect.arrayContaining([
        'Whole network',
        'School Chowk',
        'Wagon stop (eastbound)',
        'Service Road',
        'One-way Street',
        'U-turn slot',
      ]),
    );
  });

  it('puts the U-turn slot where the median opens', () => {
    const slot = buildPlaces(realGeometry('synchro_town')).find((p) => p.kind === 'uturn');
    expect(slot?.centre[0]).toBeCloseTo(458, 0);
    expect(Math.abs((slot?.centre[1] ?? 0) - 300)).toBeLessThan(4); // within the opening
  });

  it('lists no school zone, crossing, one-way street or U-turn where there is none', () => {
    expect(kinds('murree_road')).toEqual({ overview: 1, junction: 4, stop: 2, median: 1 });
    // its two directions touch: no median to list
    expect(kinds('demo_junction')).toEqual({ overview: 1, junction: 1 });
  });

  it.each(NETWORKS)('gives every place of %s a unique id and a spot on the network', (name) => {
    const geometry = realGeometry(name);
    const places = buildPlaces(geometry);
    expect(new Set(places.map((p) => p.id)).size).toBe(places.length);
    const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
    for (const { centre, radius } of places) {
      expect(centre[0]).toBeGreaterThanOrEqual(minX);
      expect(centre[0]).toBeLessThanOrEqual(maxX);
      expect(centre[1]).toBeGreaterThanOrEqual(minY);
      expect(centre[1]).toBeLessThanOrEqual(maxY);
      expect(radius).toBeGreaterThan(0);
    }
  });
});
