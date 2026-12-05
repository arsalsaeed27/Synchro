/**
 * A pulsing ring on the ground and a floating label at every active incident, so that it can be
 * found from far away. The chosen one is stronger and has a beam of light.
 */
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import { DoubleSide, type Group, type Mesh, type Sprite } from 'three';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import { useNavigation } from '@/navigation/store';
import { useIncidentMarkers } from '@/navigation/useIncidentMarkers';

import { toScene } from '../coords';
import type { Beacon as Ambulance } from '../frameState';
import { useDisposable } from '../resources';
import { labelTexture } from '../textures';

/** Closer than this the label would be in the way of what it names. */
export const LABEL_HIDE_BELOW_M = 55;
const RING_M = 7;
/** Under this distance the camera is looking AT the incident: the marking steps back. */
const CLOSE_M = 130;

interface MarkerProps {
  readonly label: string;
  readonly selected: boolean;
  /** Fixed scene position, or the live ambulance. */
  readonly at: readonly [number, number, number] | Ambulance;
}

function Marker({ label, selected, at }: MarkerProps) {
  const group = useRef<Group>(null);
  const ring = useRef<Mesh>(null);
  const text = useRef<Sprite>(null);
  const beam = useRef<Mesh>(null);
  const tag = useDisposable(
    () => labelTexture(label, selected ? '#111111' : '#ffffff', selected ? '#f2a93b' : '#8a2d2de6'),
    [label, selected],
  );

  useFrame(({ camera }) => {
    const node = group.current;
    if (!node) return;
    if ('present' in at) {
      node.visible = at.present;
      node.position.set(at.x, 0, at.z);
    }
    const distance = camera.position.distanceTo(node.position);
    const pulse = (Math.sin(performance.now() / 220) + 1) / 2;
    // the ring grows with distance so that it does not shrink to nothing in the overview
    // up close the ring shrinks so that the cones and signs inside it stay in sight
    const far = distance < CLOSE_M ? 0.75 : Math.max(1, distance / 220);
    ring.current?.scale.setScalar(far * (selected ? 1.3 : 1) * (1 + 0.15 * pulse));
    if (beam.current) beam.current.visible = distance > CLOSE_M;
    if (text.current) text.current.visible = distance > LABEL_HIDE_BELOW_M;
  });

  return (
    <group ref={group} position={'present' in at ? [0, 0, 0] : [...at]}>
      <mesh ref={ring} position={[0, 0.35, 0]} rotation={[-Math.PI / 2, 0, 0]} renderOrder={5}>
        <ringGeometry args={[RING_M * (selected ? 0.86 : 0.9), RING_M, 48]} />
        <meshBasicMaterial
          color={selected ? '#ffb020' : '#ff4040'}
          transparent
          opacity={selected ? 0.9 : 0.7}
          depthTest={false}
        />
      </mesh>
      {selected && (
        <mesh ref={beam} position={[0, 15, 0]}>
          <cylinderGeometry args={[0.5, 3.5, 30, 24, 1, true]} />
          <meshBasicMaterial
            color="#ffb020"
            transparent
            opacity={0.22}
            side={DoubleSide}
            depthWrite={false}
          />
        </mesh>
      )}
      {/* sizeAttenuation off: the same size on screen at any distance */}
      <sprite
        ref={text}
        position={[0, selected ? 15 : 13, 0]}
        scale={[tag.aspect * (selected ? 0.044 : 0.037), selected ? 0.044 : 0.037, 1]}
        renderOrder={6}
      >
        <spriteMaterial map={tag.texture} sizeAttenuation={false} depthTest={false} />
      </sprite>
    </group>
  );
}

export function Beacons({
  geometry,
  incidents,
  ambulance,
}: {
  geometry: Geometry;
  incidents: readonly CurrentIncident[];
  ambulance: Ambulance;
}) {
  const markers = useIncidentMarkers(geometry, incidents);
  const selected = useNavigation((s) => s.selected);
  return (
    <group>
      {markers.fixed.map((m) => (
        <Marker key={m.id} label={m.label} selected={m.id === selected} at={toScene(...m.centre)} />
      ))}
      {markers.moving.length > 0 && (
        <Marker
          label="Ambulance"
          selected={selected !== null && markers.moving.includes(selected)}
          at={ambulance}
        />
      )}
    </group>
  );
}
