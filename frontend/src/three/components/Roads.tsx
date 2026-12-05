/** The static road surface: asphalt, junctions, sidewalks with kerbs, markings. */
import { memo } from 'react';
import { DoubleSide } from 'three';

import { flatGeometry, wallGeometry } from '../meshes';
import { useDisposable } from '../resources';
import type { RoadLayout } from '../scene/roadLayout';

export const KERB_HEIGHT = 0.16;

function RoadsImpl({ layout }: { layout: RoadLayout }) {
  const [asphalt, junctions, walks, kerbs, medians, white, yellow] = useDisposable(
    () =>
      [
        flatGeometry(layout.asphalt, 0.04),
        flatGeometry(layout.junctions, 0.05),
        flatGeometry(layout.sidewalks, KERB_HEIGHT),
        wallGeometry(layout.kerbs, 0, KERB_HEIGHT),
        flatGeometry(layout.medians, 0.09),
        flatGeometry(layout.white, 0.07),
        flatGeometry(layout.yellow, 0.075),
      ] as const,
    [layout],
  );
  const surfaces = [
    [asphalt, '#3b3f45'],
    [junctions, '#3b3f45'],
    [walks, '#b9b2a5'],
    [kerbs, '#8f897e'],
    [medians, '#5f8f3e'],
    [white, '#eeeeea'],
    [yellow, '#f2c94c'],
  ] as const;
  return (
    <group>
      {surfaces.map(([geometry, colour], i) =>
        geometry.getAttribute('position').count ? (
          <mesh key={i} geometry={geometry} receiveShadow>
            <meshLambertMaterial color={colour} side={DoubleSide} />
          </mesh>
        ) : null,
      )}
    </group>
  );
}

export const Roads = memo(RoadsImpl);
