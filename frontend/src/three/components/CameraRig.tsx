/** Moves the camera smoothly to a preset, follows the ambulance, and keeps it above ground. */
import { OrbitControls } from '@react-three/drei';
import { useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef, type ComponentRef } from 'react';
import { Fog, Vector3 } from 'three';

import type { Geometry } from '@/api/types';

import {
  followOffset,
  junctionPose,
  overviewPose,
  signalisedJunctions,
  streetPose,
  type PresetId,
} from '../cameraPresets';
import { forwardInScene } from '../coords';
import type { Beacon } from '../frameState';

export const TRANSITION_SEC = 1.1;
const ease = (t: number): number => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);

interface Props {
  readonly geometry: Geometry;
  readonly preset: PresetId;
  readonly junction: number;
  /** Changes when a preset button is pressed again, to move back there. */
  readonly request: number;
  readonly ambulance: Beacon;
}

export function CameraRig({ geometry, preset, junction, request, ambulance }: Props) {
  const camera = useThree((s) => s.camera);
  const scene = useThree((s) => s.scene);
  const controls = useRef<ComponentRef<typeof OrbitControls>>(null);
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const overview = useMemo(() => overviewPose(geometry), [geometry]);
  const farthest = Math.max(
    700,
    1.6 * Math.hypot(overview.position[1], overview.position[2] - overview.target[2]),
  );
  // reused every frame: no allocation in the loop
  const move = useRef({
    from: new Vector3(),
    fromTarget: new Vector3(),
    to: new Vector3(),
    toTarget: new Vector3(),
    last: new Vector3(),
    delta: new Vector3(),
    progress: 1,
  });

  useEffect(() => {
    const m = move.current;
    const orbit = controls.current;
    if (!orbit) return;
    m.from.copy(camera.position);
    m.fromTarget.copy(orbit.target);
    m.progress = 0;
    if (preset === 'follow') return; // the destination moves: set every frame
    const spot = junctions[junction];
    const pose =
      preset === 'street'
        ? streetPose(geometry)
        : preset === 'junction' && spot
          ? junctionPose(spot)
          : overview;
    m.to.set(...pose.position);
    m.toTarget.set(...pose.target);
  }, [preset, junction, request, geometry, junctions, overview, camera]);

  useFrame((_, delta) => {
    const orbit = controls.current;
    const m = move.current;
    if (!orbit) return;
    const following = preset === 'follow' && ambulance.present;
    if (following) {
      const behind = followOffset(forwardInScene(ambulance.angle));
      m.toTarget.set(ambulance.x, 1.5, ambulance.z);
      m.to.set(ambulance.x + behind[0], behind[1], ambulance.z + behind[2]);
    }
    if (m.progress < 1) {
      m.progress = Math.min(1, m.progress + Math.min(delta, 0.05) / TRANSITION_SEC);
      const k = ease(m.progress);
      camera.position.lerpVectors(m.from, m.to, k);
      orbit.target.lerpVectors(m.fromTarget, m.toTarget, k);
      m.last.copy(m.toTarget);
    } else if (following) {
      // carry the camera along with the ambulance and leave the viewer's orbit alone
      m.delta.subVectors(m.toTarget, m.last);
      camera.position.add(m.delta);
      orbit.target.add(m.delta);
      m.last.copy(m.toTarget);
    }
    orbit.enabled = m.progress >= 1;
    orbit.target.y = Math.min(12, Math.max(0, orbit.target.y));
    camera.position.y = Math.max(2.5, camera.position.y);
    orbit.update();
    const distance = camera.position.distanceTo(orbit.target);
    // depth precision falls with distance: push the near plane out so road layers do not flicker
    const near = Math.max(1, Math.round(distance / 150));
    if (camera.near !== near) {
      camera.near = near;
      camera.updateProjectionMatrix();
    }
    if (scene.fog instanceof Fog) {
      scene.fog.near = distance * 1.3 + 250;
      scene.fog.far = distance * 3 + 900;
    }
  });

  return (
    <OrbitControls
      ref={controls}
      makeDefault
      enableDamping={false}
      screenSpacePanning={false}
      minDistance={9}
      maxDistance={farthest}
      maxPolarAngle={Math.PI / 2 - 0.07}
    />
  );
}
