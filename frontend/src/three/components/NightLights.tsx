/** Street lamps and vehicle headlights as glowing points. No new lights: they stay cheap. */
import { useFrame } from '@react-three/fiber';
import { AdditiveBlending, BufferAttribute, BufferGeometry, PointsMaterial } from 'three';

import { useLive } from '@/live/store';

import { toScene } from '../coords';
import { useDisposable } from '../resources';
import type { Lamp } from '../scene/placement';
import { glowTexture } from '../textures';

const MAX_VEHICLES = 800;
const LAMP_HEIGHT = 6.2;
const REACH = 1.6; // lamp heads hang this far towards the road

function glow(positions: Float32Array, color: string, size: number) {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(positions, 3));
  const map = glowTexture();
  const material = new PointsMaterial({
    map,
    color,
    size,
    transparent: true,
    depthWrite: false,
    blending: AdditiveBlending,
  });
  return [geometry, material, map] as const;
}

export function StreetLamps({ lamps }: { lamps: readonly Lamp[] }) {
  const [points, material] = useDisposable(() => {
    const positions = new Float32Array(
      lamps.flatMap((lamp) => {
        const [x, , z] = toScene(...lamp.at);
        const [dx, , dz] = toScene(...lamp.towards);
        return [x + dx * REACH, LAMP_HEIGHT, z + dz * REACH];
      }),
    );
    return glow(positions, '#ffd98a', 9);
  }, [lamps]);
  return <points geometry={points} material={material} frustumCulled={false} />;
}

export function Headlights() {
  const [points, material] = useDisposable(
    () => glow(new Float32Array(MAX_VEHICLES * 3), '#fff3c4', 4),
    [],
  );
  useFrame(() => {
    const vehicles = useLive.getState().current?.snapshot.vehicles ?? [];
    const position = points.getAttribute('position');
    const count = Math.min(MAX_VEHICLES, vehicles.length);
    for (let i = 0; i < count; i += 1) {
      const v = vehicles[i];
      if (!v) continue;
      const radians = (v.angle * Math.PI) / 180;
      // just ahead of the front bumper, which is what the stream reports
      position.setXYZ(i, v.x + Math.sin(radians) * 0.5, 0.9, -(v.y + Math.cos(radians) * 0.5));
    }
    position.needsUpdate = true;
    points.setDrawRange(0, count);
  });
  return <points geometry={points} material={material} frustumCulled={false} />;
}
