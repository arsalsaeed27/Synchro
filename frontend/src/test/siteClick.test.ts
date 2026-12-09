import { describe, expect, it } from 'vitest';

import { useNavigation } from '@/navigation/store';
import { placeSites, siteClick } from '@/three/scene/sites';

import { realGeometry } from './networks';

const sites = placeSites(realGeometry('synchro_town'));

describe('clicking a school or office', () => {
  it.each(sites.map((s) => [s.name, s] as const))('flies to %s and back again', (_, site) => {
    useNavigation.getState().reset();
    const first = siteClick(site, null);
    useNavigation.getState().go(first.target);
    expect(useNavigation.getState().command?.target).toMatchObject({
      kind: 'place',
      place: { label: site.name, centre: site.door },
    });
    const again = siteClick(site, first.open);
    expect(again).toEqual({ target: { kind: 'back' }, open: null });
  });

  it('goes to the other place when another one is clicked', () => {
    const [a, b] = sites;
    if (!a || !b) throw new Error('no places');
    expect(siteClick(b, a.name).open).toBe(b.name);
  });
});
