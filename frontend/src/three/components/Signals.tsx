/**
 * Poles, arms, lamp housings (instanced) and the lamps with their glow. Lamp colours are updated
 * from the live signal state every frame; all glows are one set of points.
 */
import { useFrame } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef } from 'react';
import {
  AdditiveBlending,
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Color,
  CylinderGeometry,
  Matrix4,
  MeshBasicMaterial,
  MeshLambertMaterial,
  PointsMaterial,
  SphereGeometry,
  Vector3,
  type InstancedMesh,
} from 'three';

import type { Geometry } from '@/api/types';
import { useLive } from '@/live/store';
import { headStage } from '@/map/palette';

import { toScene } from '../coords';
import { useDisposable } from '../resources';
import { signalMounts, type SignalMount } from '../scene/signals';
import { glowTexture } from '../textures';

interface Lamp {
  readonly mount: SignalMount;
  readonly kind: 'R' | 'Y' | 'G';
  readonly at: readonly [number, number, number];
}

const ON = { R: new Color('#ff3b30'), Y: new Color('#ffb020'), G: new Color('#34d058') };
const OFF = { R: new Color('#3a1010'), Y: new Color('#3a2e10'), G: new Color('#103a18') };
const BLACK = new Color('#000000');
const HEIGHT = 5.6;
const PED_HEIGHT = 2.9;

function lampsOf(mount: SignalMount): Lamp[] {
  const kinds = mount.pedestrian ? (['R', 'G'] as const) : (['R', 'Y', 'G'] as const);
  const base = mount.pedestrian ? mount.pole : mount.head;
  const top = (mount.pedestrian ? PED_HEIGHT : HEIGHT) + 0.55;
  return kinds.map((kind, i) => {
    const [x, , z] = toScene(...base);
    const [fx, , fz] = toScene(...mount.forward);
    // on the face of the housing that looks at the approaching traffic
    return { mount, kind, at: [x - fx * 0.34, top - i * 0.55, z - fz * 0.34] };
  });
}

const liveSignals = () => useLive.getState().current?.snapshot.signals;

export function Signals({
  geometry,
  read = liveSignals,
}: {
  geometry: Geometry;
  /** Where the lamp states come from: the live stream unless told otherwise. */
  read?: () => ReturnType<typeof liveSignals>;
}) {
  const mounts = useMemo(() => signalMounts(geometry), [geometry]);
  const lamps = useMemo(() => mounts.flatMap(lampsOf), [mounts]);
  const poles = useRef<InstancedMesh>(null);
  const arms = useRef<InstancedMesh>(null);
  const boxes = useRef<InstancedMesh>(null);
  const bulbs = useRef<InstancedMesh>(null);

  const [pole, arm, housing, bulb, steel, black, glowing] = useDisposable(
    () =>
      [
        new CylinderGeometry(0.13, 0.16, 1, 8),
        new BoxGeometry(1, 0.12, 0.12),
        new BoxGeometry(0.75, 1.9, 0.5),
        new SphereGeometry(0.27, 12, 8),
        new MeshLambertMaterial({ color: '#2b2f36' }),
        new MeshLambertMaterial({ color: '#16181c' }),
        new MeshBasicMaterial(),
      ] as const,
    [],
  );
  const [halo, haloMaterial, map] = useDisposable(() => {
    const points = new BufferGeometry();
    points.setAttribute(
      'position',
      new BufferAttribute(new Float32Array(lamps.flatMap((l) => l.at)), 3),
    );
    points.setAttribute('color', new BufferAttribute(new Float32Array(lamps.length * 3), 3));
    const texture = glowTexture();
    const material = new PointsMaterial({
      map: texture,
      size: 4.6,
      vertexColors: true,
      transparent: true,
      depthWrite: false,
      blending: AdditiveBlending,
    });
    return [points, material, texture] as const;
  }, [lamps]);

  useLayoutEffect(() => {
    const matrix = new Matrix4();
    const stretch = new Vector3();
    mounts.forEach((mount, i) => {
      const height = mount.pedestrian ? PED_HEIGHT : HEIGHT;
      const [px, , pz] = toScene(...mount.pole);
      const [hx, , hz] = toScene(...(mount.pedestrian ? mount.pole : mount.head));
      poles.current?.setMatrixAt(
        i,
        matrix.makeScale(1, height + 0.8, 1).setPosition(px, (height + 0.8) / 2, pz),
      );
      const reach = Math.hypot(hx - px, hz - pz);
      arms.current?.setMatrixAt(
        i,
        matrix
          .makeRotationY(Math.atan2(-(hz - pz), hx - px))
          .scale(stretch.set(Math.max(0.01, reach), 1, 1))
          .setPosition((px + hx) / 2, height + 0.75, (pz + hz) / 2),
      );
      const [fx, , fz] = toScene(...mount.forward);
      const size = mount.pedestrian ? 0.7 : 1;
      boxes.current?.setMatrixAt(
        i,
        matrix
          .makeRotationY(Math.atan2(fx, fz))
          .scale(stretch.set(1, size, 1))
          .setPosition(hx, height + (mount.pedestrian ? 0.28 : 0), hz),
      );
    });
    lamps.forEach((lamp, i) => {
      bulbs.current?.setMatrixAt(i, matrix.makeTranslation(...lamp.at));
      bulbs.current?.setColorAt(i, OFF[lamp.kind]);
    });
    for (const mesh of [poles.current, arms.current, boxes.current, bulbs.current]) {
      if (!mesh) continue;
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
    }
  }, [mounts, lamps]);

  const shown = useRef('');
  useFrame(() => {
    const signals = read();
    const mesh = bulbs.current;
    if (!signals || !mesh) return;
    let key = '';
    for (const tls of geometry.tls) key += `${signals[tls.id]?.phase}${signals[tls.id]?.stage};`;
    if (key === shown.current) return; // nothing changed: nothing to upload
    shown.current = key;
    const colour = halo.getAttribute('color');
    lamps.forEach((lamp, i) => {
      const tls = geometry.tls.find((t) => t.id === lamp.mount.tlsId);
      const stage = tls ? headStage(tls, lamp.mount.approach, signals[tls.id]) : null;
      // a pedestrian head shows walk only while its phase is green, otherwise don't walk
      const lit = lamp.mount.pedestrian ? (stage === 'G' ? 'G' : 'R') : stage;
      const on = lit === lamp.kind;
      mesh.setColorAt(i, on ? ON[lamp.kind] : OFF[lamp.kind]);
      const glow = on ? ON[lamp.kind] : BLACK;
      colour.setXYZ(i, glow.r, glow.g, glow.b);
    });
    colour.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  });

  return (
    <group userData={{ textures: map.id }}>
      <instancedMesh ref={poles} args={[pole, steel, mounts.length]} />
      <instancedMesh ref={arms} args={[arm, steel, mounts.length]} />
      <instancedMesh ref={boxes} args={[housing, black, mounts.length]} />
      <instancedMesh ref={bulbs} args={[bulb, glowing, lamps.length]} />
      <points geometry={halo} material={haloMaterial} frustumCulled={false} />
    </group>
  );
}
