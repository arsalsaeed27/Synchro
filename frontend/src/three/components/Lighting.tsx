/** Sky, haze, ground and a sun whose shadow box follows the camera's target. */
import { useFrame, useThree } from '@react-three/fiber';
import { useEffect, useRef } from 'react';
import type { DirectionalLight } from 'three';

import { lighting } from '../scene/daylight';
import { Sky } from './Sky';

const SHADOW_HALF = 120;

export function Lighting({ shadows, light: level = 1 }: { shadows: boolean; light?: number }) {
  const look = lighting(level);
  const sun = useRef<DirectionalLight>(null);
  const scene = useThree((s) => s.scene);

  useEffect(() => {
    const light = sun.current;
    if (!light) return;
    scene.add(light.target);
    return () => {
      scene.remove(light.target);
      light.shadow.map?.dispose();
    };
  }, [scene]);

  useFrame(({ camera, controls }) => {
    const light = sun.current;
    if (!light) return;
    const target =
      (controls as { target?: { x: number; z: number } } | null)?.target ?? camera.position;
    // the sun from the west, the moon from above and to the other side
    const moon = 1 - Math.min(1, level * 1.2);
    light.position.set(target.x - 70 + 150 * moon, 130 - 20 * moon, target.z + 55 - 100 * moon);
    light.target.position.set(target.x, 0, target.z);
  });

  return (
    <>
      <color attach="background" args={[look.sky]} />
      <fog attach="fog" args={[look.sky, 600, 3200]} />
      <Sky light={level} />
      {/* soft ambient light: ground and walls are never black */}
      <hemisphereLight args={[look.ambientSky, look.ambientGround]} intensity={look.ambient} />
      <directionalLight
        ref={sun}
        color={look.sunColor}
        intensity={look.sun}
        castShadow={shadows}
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0005}
        shadow-camera-left={-SHADOW_HALF}
        shadow-camera-right={SHADOW_HALF}
        shadow-camera-top={SHADOW_HALF}
        shadow-camera-bottom={-SHADOW_HALF}
        shadow-camera-near={10}
        shadow-camera-far={420}
      />
    </>
  );
}

export function Ground({ bounds, light = 1 }: { bounds: readonly number[]; light?: number }) {
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = bounds;
  const margin = 900;
  return (
    <mesh
      position={[(minX + maxX) / 2, -0.02, -(minY + maxY) / 2]}
      rotation={[-Math.PI / 2, 0, 0]}
      receiveShadow
    >
      <planeGeometry args={[maxX - minX + 2 * margin, maxY - minY + 2 * margin]} />
      <meshLambertMaterial color={lighting(light).ground} />
    </mesh>
  );
}
