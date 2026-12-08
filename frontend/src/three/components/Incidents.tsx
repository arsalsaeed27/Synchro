/** Cones, barriers, speed signs, surge markers, and the ring and beam of a pre-empted junction. */
import { useFrame } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  BoxGeometry,
  ConeGeometry,
  Matrix4,
  MeshLambertMaterial,
  type Group,
  type InstancedMesh,
  type MeshBasicMaterial,
} from 'three';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import { preemptedJunctions } from '@/live/preemption';
import { useLive } from '@/live/store';

import { signalisedJunctions, type SignalisedJunction } from '../cameraPresets';
import { toScene } from '../coords';
import type { Beacon } from '../frameState';
import { useDisposable } from '../resources';
import { incidentProps, type Placed } from '../scene/incidents';
import { speedSignTexture, textTexture } from '../textures';

const turn = (p: Placed): number => Math.atan2(p.direction[1], p.direction[0]);

function Instances({
  items,
  geometry,
  material,
  height,
}: {
  items: readonly Placed[];
  geometry: ConeGeometry | BoxGeometry;
  material: MeshLambertMaterial;
  height: number;
}) {
  const mesh = useRef<InstancedMesh>(null);
  useLayoutEffect(() => {
    const matrix = new Matrix4();
    items.forEach((item, i) => {
      const [x, , z] = toScene(...item.at);
      mesh.current?.setMatrixAt(i, matrix.makeRotationY(turn(item)).setPosition(x, height, z));
    });
    if (mesh.current) {
      mesh.current.instanceMatrix.needsUpdate = true;
      mesh.current.computeBoundingSphere();
    }
  }, [items, height]);
  if (!items.length) return null;
  return (
    <instancedMesh
      key={items.length}
      ref={mesh}
      args={[geometry, material, items.length]}
      castShadow
    />
  );
}

function Sign({ at, kmh }: { at: readonly [number, number]; kmh: number }) {
  const texture = useDisposable(() => speedSignTexture(kmh), [kmh]);
  return (
    <group position={toScene(...at)}>
      <mesh position={[0, 1.2, 0]}>
        <cylinderGeometry args={[0.07, 0.07, 2.4, 8]} />
        <meshLambertMaterial color="#4a515b" />
      </mesh>
      <sprite position={[0, 2.9, 0]} scale={[1.7, 1.7, 1]}>
        <spriteMaterial map={texture} />
      </sprite>
    </group>
  );
}

function Surge({ at, label }: { at: readonly [number, number]; label: string }) {
  const texture = useDisposable(() => textTexture(label, '#ffffff', '#7b3fe4e0'), [label]);
  const arrow = useRef<Group>(null);
  useFrame(() => {
    if (arrow.current) arrow.current.position.y = 6 + Math.sin(performance.now() / 250) * 0.6;
  });
  return (
    <group position={toScene(...at)}>
      <group ref={arrow}>
        <mesh rotation={[Math.PI, 0, 0]}>
          <coneGeometry args={[1.4, 2.6, 4]} />
          <meshBasicMaterial color="#9b5cff" />
        </mesh>
      </group>
      <sprite position={[0, 10, 0]} scale={[16, 3, 1]}>
        <spriteMaterial map={texture} depthTest={false} />
      </sprite>
    </group>
  );
}

/** Ring on the ground and a beam of light over a junction held for the ambulance. */
function Preempted({ junction }: { junction: SignalisedJunction }) {
  const ring = useRef<MeshBasicMaterial>(null);
  const beam = useRef<MeshBasicMaterial>(null);
  useFrame(() => {
    const red = Math.floor(performance.now() / 300) % 2 === 0;
    ring.current?.color.setHex(red ? 0xff3030 : 0x3070ff);
    beam.current?.color.setHex(red ? 0xff3030 : 0x3070ff);
  });
  return (
    <group position={toScene(...junction.centre)}>
      <mesh position={[0, 0.25, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[13, 15.5, 64]} />
        <meshBasicMaterial ref={ring} transparent opacity={0.85} />
      </mesh>
      <mesh position={[0, 20, 0]}>
        <cylinderGeometry args={[2.5, 12, 40, 32, 1, true]} />
        <meshBasicMaterial ref={beam} transparent opacity={0.16} side={2} depthWrite={false} />
      </mesh>
    </group>
  );
}

interface Props {
  readonly geometry: Geometry;
  readonly incidents: readonly CurrentIncident[];
  readonly ambulance: Beacon;
}

export function Incidents({ geometry, incidents, ambulance }: Props) {
  // the page builds a new array on every render: rebuild the props only when the content changes
  const key = JSON.stringify(incidents);
  const props = useMemo(
    () => incidentProps(geometry, JSON.parse(key) as CurrentIncident[]),
    [geometry, key],
  );
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const [held, setHeld] = useState('');
  useFrame(() => {
    const { decisions, t } = useLive.getState();
    const next = ambulance.present ? preemptedJunctions(decisions, t).join(' ') : '';
    if (next !== held) setHeld(next);
  });
  const [cone, barrier, orange, striped, white, patch, broken] = useDisposable(
    () =>
      [
        new ConeGeometry(0.38, 1.05, 10),
        new BoxGeometry(0.45, 1, 3),
        new MeshLambertMaterial({ color: '#ff7a1a', emissive: '#5a2400' }),
        new MeshLambertMaterial({ color: '#f2f2ee', emissive: '#7a1f1f' }),
        new MeshLambertMaterial({ color: '#ffffff', emissive: '#333333' }),
        new BoxGeometry(2.2, 0.12, 1.6),
        new MeshLambertMaterial({ color: '#6b5a47' }),
      ] as const,
    [],
  );

  return (
    <group>
      <Instances items={props.cones} geometry={cone} material={orange} height={0.6} />
      <Instances items={props.whiteCones} geometry={cone} material={white} height={0.6} />
      <Instances items={props.rubble} geometry={patch} material={broken} height={0.12} />
      <Instances items={props.barriers} geometry={barrier} material={striped} height={0.6} />
      {props.speedSigns.map((sign, i) => (
        <Sign key={i} at={sign.at} kmh={sign.kmh} />
      ))}
      {props.surges.map((surge, i) => (
        <Surge key={i} at={surge.at} label={surge.label} />
      ))}
      {junctions
        .filter((j) => held.split(' ').includes(j.id))
        .map((j) => (
          <Preempted key={j.id} junction={j} />
        ))}
    </group>
  );
}
