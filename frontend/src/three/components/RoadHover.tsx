/** An unseen sheet over the ground that reports which road the pointer is on. */
import type { Geometry } from '@/api/types';
import { size } from '@/map/geometry';
import { edgeAt } from '@/map/roadName';

import { toScene } from '../coords';

interface Props {
  readonly geometry: Geometry;
  readonly onHover: (edge: string | null) => void;
}

export function RoadHover({ geometry, onHover }: Props) {
  const [width, height] = size(geometry.bounds);
  const [minX = 0, minY = 0] = geometry.bounds;
  return (
    <mesh
      visible={false}
      position={toScene(minX + width / 2, minY + height / 2, 0.1)}
      rotation={[-Math.PI / 2, 0, 0]}
      onPointerMove={(event) => {
        // scene z is minus SUMO y (coords.toScene)
        onHover(edgeAt(geometry, [event.point.x, -event.point.z]));
      }}
      onPointerOut={() => {
        onHover(null);
      }}
    >
      <planeGeometry args={[width, height]} />
    </mesh>
  );
}
