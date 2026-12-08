/** Falling rain over a darkened patch of ground, or a grey-brown haze. */
import { useFrame } from '@react-three/fiber';
import { useMemo } from 'react';
import { BufferAttribute, BufferGeometry, DoubleSide, LineBasicMaterial } from 'three';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';

import { toScene } from '../coords';
import { useDisposable } from '../resources';
import { weatherAreas, type WeatherArea } from '../scene/weather';

const TOP_M = 45;
const STREAK_M = 2.6;
const FALL_MPS = 38;
const MAX_STREAKS = 6000;

function Rain({ area }: { area: WeatherArea }) {
  const [streaks, material] = useDisposable(() => {
    const count = Math.min(MAX_STREAKS, Math.round(area.radius * area.radius * 0.16));
    const positions = new Float32Array(count * 6);
    for (let i = 0; i < count; i += 1) {
      const turn = Math.random() * 2 * Math.PI;
      const out = Math.sqrt(Math.random()) * area.radius; // even over the circle
      const x = Math.cos(turn) * out;
      const z = Math.sin(turn) * out;
      const y = Math.random() * TOP_M;
      positions.set([x, y, z, x, y + STREAK_M, z], i * 6);
    }
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(positions, 3));
    const line = new LineBasicMaterial({ color: '#cfe4ff', transparent: true, opacity: 0.75 });
    return [geometry, line] as const;
  }, [area.radius]);

  useFrame((_, delta) => {
    const position = streaks.getAttribute('position');
    const drop = Math.min(0.1, delta) * FALL_MPS;
    for (let i = 0; i < position.count; i += 2) {
      let y = position.getY(i) - drop;
      if (y < 0) y += TOP_M;
      position.setY(i, y);
      position.setY(i + 1, y + STREAK_M);
    }
    position.needsUpdate = true;
  });

  return (
    <group position={toScene(...area.centre)}>
      <lineSegments geometry={streaks} material={material} frustumCulled={false} />
      {/* wet, darker ground */}
      <mesh position={[0, 0.3, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[area.radius, 64]} />
        <meshBasicMaterial color="#0b1524" transparent opacity={0.28} depthWrite={false} />
      </mesh>
    </group>
  );
}

/** Stacked see-through layers: they add up, so roads and buildings fade the more there is. */
function Smog({ area }: { area: WeatherArea }) {
  const layers = useMemo(() => [1.5, 4, 7, 10, 13, 17], []);
  return (
    <group position={toScene(...area.centre)}>
      {layers.map((height, i) => (
        <mesh key={height} position={[0, height, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <circleGeometry args={[area.radius * (1 - i * 0.05), 64]} />
          <meshBasicMaterial
            color="#9c8f76"
            transparent
            opacity={0.2}
            side={DoubleSide}
            depthWrite={false}
          />
        </mesh>
      ))}
      <mesh position={[0, 9, 0]}>
        <cylinderGeometry args={[area.radius * 0.8, area.radius, 18, 48, 1, true]} />
        <meshBasicMaterial
          color="#8d8069"
          transparent
          opacity={0.18}
          side={DoubleSide}
          depthWrite={false}
        />
      </mesh>
    </group>
  );
}

export function WeatherEffects({
  geometry,
  incidents,
}: {
  geometry: Geometry;
  incidents: readonly CurrentIncident[];
}) {
  return (
    <group>
      {weatherAreas(geometry, incidents).map((area) =>
        area.kind === 'rain' ? (
          <Rain key={area.id} area={area} />
        ) : (
          <Smog key={area.id} area={area} />
        ),
      )}
    </group>
  );
}
