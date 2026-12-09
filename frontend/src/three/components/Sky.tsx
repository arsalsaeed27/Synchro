/** A gradient sky dome and fixed stars. Both follow the camera's position, never its turning. */
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import {
  BackSide,
  BufferAttribute,
  BufferGeometry,
  Color,
  type Group,
  type PointsMaterial,
  type ShaderMaterial,
} from 'three';

import { useDisposable } from '../resources';
import { lighting } from '../scene/daylight';
import { RADIUS, starField } from '../scene/stars';

const VERTEX = `
varying float vHeight;
void main() {
  vHeight = normalize(position).y;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const FRAGMENT = `
uniform vec3 horizon;
uniform vec3 zenith;
varying float vHeight;
void main() {
  gl_FragColor = vec4(mix(horizon, zenith, smoothstep(0.0, 0.7, vHeight)), 1.0);
}`;

export function Sky({ light }: { light: number }) {
  const group = useRef<Group>(null);
  const dome = useRef<ShaderMaterial>(null);
  const stars = useRef<PointsMaterial>(null);
  const [geometry] = useDisposable(() => {
    const { positions, brightness } = starField();
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(new Float32Array(positions), 3));
    g.setAttribute(
      'color',
      new BufferAttribute(new Float32Array(brightness.flatMap((b) => [b, b, b * 1.05])), 3),
    );
    return [g] as const;
  }, []);

  useFrame(({ camera }) => {
    group.current?.position.copy(camera.position);
    const look = lighting(light);
    if (dome.current) {
      (dome.current.uniforms.horizon?.value as Color).set(look.sky);
      (dome.current.uniforms.zenith?.value as Color).set(look.zenith);
    }
    if (stars.current) stars.current.opacity = look.stars;
  });

  if (light >= 0.995) return null; // full day: the plain background, as before
  return (
    <group ref={group}>
      <mesh renderOrder={-20} frustumCulled={false}>
        <sphereGeometry args={[RADIUS * 1.1, 24, 12]} />
        <shaderMaterial
          ref={dome}
          vertexShader={VERTEX}
          fragmentShader={FRAGMENT}
          uniforms={{ horizon: { value: new Color() }, zenith: { value: new Color() } }}
          side={BackSide}
          depthWrite={false}
          depthTest={false}
          fog={false}
        />
      </mesh>
      <points geometry={geometry} renderOrder={-19} frustumCulled={false}>
        <pointsMaterial
          ref={stars}
          vertexColors
          size={2.2}
          sizeAttenuation={false}
          transparent
          depthWrite={false}
          depthTest={false}
          fog={false}
        />
      </points>
    </group>
  );
}
