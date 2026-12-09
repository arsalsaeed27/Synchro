/** Buildings, trees and street lamps: static, built once per network and quality. */
import { memo, useLayoutEffect, useRef } from 'react';
import {
  BoxGeometry,
  Color,
  CylinderGeometry,
  IcosahedronGeometry,
  Matrix4,
  MeshLambertMaterial,
  type InstancedMesh,
} from 'three';
import type { WebGLProgramParametersWithUniforms } from 'three';

import { toScene } from '../coords';
import { useDisposable } from '../resources';
import type { Environment as City, Lamp, Tree } from '../scene/placement';
import { textTexture, windowTexture } from '../textures';
import { buildingGeometries } from './buildingGeometry';

const LEAVES = ['#3f7d2c', '#4f8f34', '#2f6b2a', '#5d9a3a'].map((c) => new Color(c));

function Trees({ trees, shadows }: { trees: readonly Tree[]; shadows: boolean }) {
  const trunks = useRef<InstancedMesh>(null);
  const crowns = useRef<InstancedMesh>(null);
  const [trunk, crown, bark, leaf] = useDisposable(
    () =>
      [
        new CylinderGeometry(0.22, 0.32, 2.6, 6),
        new IcosahedronGeometry(1, 0),
        new MeshLambertMaterial({ color: '#6b4a2e', flatShading: true }),
        new MeshLambertMaterial({ color: '#ffffff', flatShading: true }),
      ] as const,
    [],
  );
  useLayoutEffect(() => {
    const matrix = new Matrix4();
    trees.forEach((tree, i) => {
      const [x, , z] = toScene(...tree.at);
      trunks.current?.setMatrixAt(i, matrix.makeTranslation(x, 1.3, z));
      const r = tree.radius;
      crowns.current?.setMatrixAt(
        i,
        matrix.makeScale(r, r * 1.1, r).setPosition(x, 2.4 + r * 0.8, z),
      );
      crowns.current?.setColorAt(i, LEAVES[i % LEAVES.length] ?? new Color('#4f8f34'));
    });
    for (const mesh of [trunks.current, crowns.current]) {
      if (!mesh) continue;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      mesh.computeBoundingSphere();
    }
  }, [trees]);
  return (
    <>
      <instancedMesh
        key={`t${trees.length}`}
        ref={trunks}
        args={[trunk, bark, trees.length]}
        castShadow={shadows}
      />
      <instancedMesh
        key={`c${trees.length}`}
        ref={crowns}
        args={[crown, leaf, trees.length]}
        castShadow={shadows}
      />
    </>
  );
}

function Lamps({ lamps }: { lamps: readonly Lamp[] }) {
  const poles = useRef<InstancedMesh>(null);
  const arms = useRef<InstancedMesh>(null);
  const heads = useRef<InstancedMesh>(null);
  const [pole, arm, head, steel, glass] = useDisposable(
    () =>
      [
        new CylinderGeometry(0.09, 0.13, 6, 6),
        new BoxGeometry(0.1, 0.1, 1.4),
        new BoxGeometry(0.35, 0.18, 0.6),
        new MeshLambertMaterial({ color: '#4a515b' }),
        new MeshLambertMaterial({ color: '#fff4c4', emissive: '#c9b96a' }),
      ] as const,
    [],
  );
  useLayoutEffect(() => {
    const matrix = new Matrix4();
    lamps.forEach((lamp, i) => {
      const [x, , z] = toScene(...lamp.at);
      const [dx, , dz] = toScene(...lamp.towards);
      const turn = Math.atan2(dx, dz); // local +z points at the road
      poles.current?.setMatrixAt(i, matrix.makeTranslation(x, 3, z));
      arms.current?.setMatrixAt(
        i,
        matrix.makeRotationY(turn).setPosition(x + dx * 0.7, 5.95, z + dz * 0.7),
      );
      heads.current?.setMatrixAt(
        i,
        matrix.makeRotationY(turn).setPosition(x + dx * 1.35, 5.85, z + dz * 1.35),
      );
    });
    for (const mesh of [poles.current, arms.current, heads.current]) {
      if (!mesh) continue;
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
    }
  }, [lamps]);
  return (
    <>
      <instancedMesh ref={poles} args={[pole, steel, lamps.length]} />
      <instancedMesh ref={arms} args={[arm, steel, lamps.length]} />
      <instancedMesh ref={heads} args={[head, glass, lamps.length]} />
    </>
  );
}

/** Some window panes (about one in six, fixed per pane) glow warm yellow when it is dark. */
function litWindows(shader: WebGLProgramParametersWithUniforms, night: { value: number }): void {
  shader.uniforms.uNight = night;
  shader.vertexShader = shader.vertexShader
    .replace(
      '#include <common>',
      `#include <common>
varying vec3 vSpot;`,
    )
    .replace(
      '#include <begin_vertex>',
      `#include <begin_vertex>
vSpot = (modelMatrix * vec4(position, 1.0)).xyz;`,
    );
  shader.fragmentShader = shader.fragmentShader
    .replace(
      '#include <common>',
      `#include <common>
varying vec3 vSpot;
uniform float uNight;`,
    )
    .replace(
      '#include <emissivemap_fragment>',
      `#include <emissivemap_fragment>
      {
        vec3 pane = texture2D(map, vMapUv).rgb;
        float glass = 1.0 - smoothstep(0.35, 0.55, dot(pane, vec3(0.333)));
        vec2 cell = floor(vMapUv * vec2(2.0, 1.0)) + floor(vSpot.xz * 0.37) + floor(vSpot.y / 3.0);
        float chance = fract(sin(dot(cell, vec2(12.9898, 78.233))) * 43758.5453);
        totalEmissiveRadiance += vec3(1.0, 0.72, 0.28) * glass * step(chance, 0.16) * uNight * 1.6;
      }`,
    );
}

function EnvironmentImpl({
  city,
  detail,
  labels = true,
  shadows,
  night = 0,
}: {
  /** 0 by day, 1 at night: how many windows glow. */
  night?: number;
  city: City;
  detail: boolean;
  labels?: boolean;
  shadows: boolean;
}) {
  const [walls, trim] = useDisposable(
    () => buildingGeometries(city.buildings, detail),
    [city, detail],
  );
  const [windows, sign] = useDisposable(
    () => [windowTexture(), textTexture('PUBLIC SCHOOL', '#0E1116', '#f2c94c')] as const,
    [],
  );
  const lit = useRef({ value: 0 });
  const [facade, plain] = useDisposable(() => {
    const material = new MeshLambertMaterial({ map: windows, vertexColors: true });
    material.onBeforeCompile = (shader) => {
      litWindows(shader, lit.current);
    };
    return [material, new MeshLambertMaterial({ vertexColors: true })] as const;
  }, [windows]);
  lit.current.value = night; // read by the shader every frame
  const school = city.buildings.find((b) => b.kind === 'school');
  return (
    <group name="environment">
      <mesh geometry={walls} material={facade} castShadow={shadows} receiveShadow />
      <mesh geometry={trim} material={plain} castShadow={shadows} />
      {labels && school && (
        <sprite position={toScene(...school.centre, school.height + 3)} scale={[22, 4.1, 1]}>
          <spriteMaterial map={sign} />
        </sprite>
      )}
      <Trees trees={city.trees} shadows={shadows} />
      <Lamps lamps={city.lamps} />
    </group>
  );
}

export const Environment = memo(EnvironmentImpl);
