/**
 * Moves the camera smoothly where asked, follows the ambulance, remembers the view before each
 * jump, and keeps the camera above ground. The user's input always wins: touching the controls
 * ends a move at once.
 */
import { OrbitControls } from '@react-three/drei';
import { useFrame, useThree } from '@react-three/fiber';
import { useCallback, useEffect, useMemo, useRef, type ComponentRef } from 'react';
import { Fog, Vector3 } from 'three';

import type { Geometry } from '@/api/types';
import { viewMemory } from '@/navigation/viewpoint';

import {
  followOffset,
  junctionPose,
  overviewPose,
  signalisedJunctions,
  streetPose,
  type Pose,
  type PresetId,
} from '../cameraPresets';
import { isReplay, type CameraRequest, type Interaction } from '../cameraRequest';
import { forwardInScene } from '../coords';
import type { Beacon } from '../frameState';

export const TRANSITION_SEC = 1.1;
const MIN_DISTANCE = 9;
const ease = (t: number): number => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);

interface Saved {
  readonly pose: Pose;
  readonly preset: PresetId | null;
}

interface Props {
  readonly geometry: Geometry;
  readonly request: CameraRequest | null;
  /** Follow keeps going between requests, so the rig needs to know it is on. */
  readonly preset: PresetId | null;
  readonly ambulance: Beacon;
  readonly interaction: Interaction;
  /** "Back" restored a view that had this preset. */
  readonly onRestored: (preset: PresetId | null) => void;
  readonly onHistory: (canGoBack: boolean) => void;
}

export function CameraRig(props: Props) {
  const { geometry, request, preset, ambulance, interaction, onRestored, onHistory } = props;
  const camera = useThree((s) => s.camera);
  const scene = useThree((s) => s.scene);
  const controls = useRef<ComponentRef<typeof OrbitControls>>(null);
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const overview = useMemo(() => overviewPose(geometry), [geometry]);
  const farthest = Math.max(
    700,
    1.6 * Math.hypot(overview.position[1], overview.position[2] - overview.target[2]),
  );
  const memory = useRef(viewMemory<Saved>());
  const current = useRef(preset);
  const handled = useRef<number | undefined>(undefined);
  const seqAtMount = useRef(request?.seq);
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

  /** Start a smooth move from wherever the camera is now. */
  const fly = useCallback(
    (pose: Pose | null) => {
      const m = move.current;
      const orbit = controls.current;
      if (!orbit) return;
      m.from.copy(camera.position);
      m.fromTarget.copy(orbit.target);
      m.progress = 0;
      if (!pose) return; // following: the destination is set every frame
      m.to.set(...pose.position);
      m.toTarget.set(...pose.target);
    },
    [camera],
  );

  // the first view of a new canvas, which has no history
  useEffect(() => {
    onHistory(false);
    controls.current?.target.set(...overview.target);
    controls.current?.update();
  }, [overview, onHistory]);

  useEffect(() => {
    const orbit = controls.current;
    if (!orbit || !request || request.seq === handled.current) return;
    handled.current = request.seq;
    const { action } = request;
    // a rebuilt canvas (quality change) must not repeat an old "back" or zoom
    const replay = isReplay(request, seqAtMount.current);
    if (replay && (action.kind === 'back' || action.kind === 'zoom')) return;
    const remember = () => {
      // a canvas that was just created has no view worth going back to
      if (replay) return;
      memory.current.remember({
        pose: { position: camera.position.toArray(), target: orbit.target.toArray() },
        preset: current.current,
      });
      onHistory(true);
    };
    switch (action.kind) {
      case 'preset': {
        remember();
        const spot = junctions[action.junction];
        if (action.preset === 'follow') fly(null);
        else if (action.preset === 'street') fly(streetPose(geometry));
        else if (action.preset === 'junction' && spot) fly(junctionPose(spot));
        else fly(overview);
        break;
      }
      case 'pose':
        remember();
        fly(action.pose);
        break;
      case 'back': {
        const saved = memory.current.restore();
        if (saved) {
          fly(saved.preset === 'follow' && ambulance.present ? null : saved.pose);
          onRestored(saved.preset);
        }
        onHistory(false);
        break;
      }
      case 'zoom': {
        move.current.progress = 1;
        const offset = camera.position.clone().sub(orbit.target);
        offset.setLength(
          Math.min(farthest, Math.max(MIN_DISTANCE, offset.length() * action.factor)),
        );
        camera.position.copy(orbit.target).add(offset);
        orbit.update();
        break;
      }
    }
  }, [
    request,
    geometry,
    junctions,
    overview,
    camera,
    farthest,
    ambulance,
    fly,
    onRestored,
    onHistory,
  ]);

  useEffect(() => {
    current.current = preset;
  }, [preset]);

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
      minDistance={MIN_DISTANCE}
      maxDistance={farthest}
      maxPolarAngle={Math.PI / 2 - 0.07}
      onStart={() => {
        interaction.dragging = true;
        move.current.progress = 1; // the user takes over: stop moving
        move.current.last.copy(move.current.toTarget);
      }}
      onEnd={() => {
        interaction.dragging = false;
      }}
    />
  );
}
