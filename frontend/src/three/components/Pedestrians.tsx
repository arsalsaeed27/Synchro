/** Waiting and crossing figures at each crossing (see scene/pedestrians.ts for what they mean). */
import { useFrame } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef } from 'react';
import {
  BoxGeometry,
  Color,
  CylinderGeometry,
  Matrix4,
  MeshLambertMaterial,
  SphereGeometry,
  type InstancedMesh,
} from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

import type { Geometry } from '@/api/types';
import { useLive } from '@/live/store';

import { useDisposable } from '../resources';
import {
  MAX_PEDESTRIANS,
  NOBODY,
  crossingsOf,
  stepWalk,
  walkProgress,
  writePedestrians,
  type WalkState,
} from '../scene/pedestrians';

const SHIRTS = ['#e85d9c', '#2f7ed8', '#f2a93b', '#2fa36b', '#8e44ad', '#d94b3d'].map(
  (c) => new Color(c),
);
const PER_CROSSING = MAX_PEDESTRIANS * 2; // a group walking and another already waiting

export function Pedestrians({ geometry }: { geometry: Geometry }) {
  const crossings = useMemo(() => crossingsOf(geometry), [geometry]);
  const capacity = Math.max(1, crossings.length * PER_CROSSING);
  const mesh = useRef<InstancedMesh>(null);
  const [figure, cloth] = useDisposable(() => {
    const parts = [
      new CylinderGeometry(0.22, 0.28, 1.1, 8).translate(0, 0.95, 0),
      new SphereGeometry(0.2, 10, 8).translate(0, 1.72, 0),
      new BoxGeometry(0.34, 0.45, 0.22).translate(0, 0.22, 0),
    ];
    const merged = mergeGeometries(parts);
    for (const part of parts) part.dispose();
    return [merged, new MeshLambertMaterial()] as const;
  }, []);
  const walks = useRef<WalkState[]>([]);
  const buffer = useMemo(() => new Float32Array(PER_CROSSING * 3), []);
  const matrix = useMemo(() => new Matrix4(), []);

  useLayoutEffect(() => {
    walks.current = crossings.map(() => NOBODY);
    for (let i = 0; i < capacity; i += 1) {
      mesh.current?.setColorAt(i, SHIRTS[i % SHIRTS.length] ?? new Color('#2f7ed8'));
    }
  }, [crossings, capacity]);

  useFrame(() => {
    const target = mesh.current;
    const { current } = useLive.getState();
    if (!target) return;
    let count = 0;
    if (current) {
      const { snapshot } = current;
      const now = performance.now();
      crossings.forEach((crossing, index) => {
        const tls = geometry.tls.find((t) => t.id === crossing.tlsId);
        const signal = snapshot.signals[crossing.tlsId];
        const phase = tls?.phases.find((p) => p.name === signal?.phase);
        const walkGreen = signal?.stage === 'G' && (phase?.approaches.includes('P') ?? false);
        const waiting = snapshot.queues[crossing.tlsId]?.P ?? 0;
        const crossingLength = Math.hypot(
          crossing.b[0] - crossing.a[0],
          crossing.b[1] - crossing.a[1],
        );
        const state = stepWalk(walks.current[index] ?? NOBODY, {
          t: snapshot.t,
          walkGreen,
          waiting,
          crossingLength,
        });
        walks.current[index] = state;
        const n = writePedestrians(
          crossing,
          walkGreen ? 0 : waiting,
          state.walkers,
          walkProgress(state, snapshot.t, crossingLength),
          buffer,
        );
        for (let i = 0; i < n; i += 1) {
          const bob = i < state.walkers ? Math.abs(Math.sin(now / 130 + i)) * 0.12 : 0;
          matrix
            .makeRotationY((-(buffer[i * 3 + 2] ?? 0) * Math.PI) / 180)
            .setPosition(buffer[i * 3] ?? 0, bob, -(buffer[i * 3 + 1] ?? 0));
          target.setMatrixAt(count++, matrix);
        }
      });
    }
    target.count = count;
    target.instanceMatrix.needsUpdate = true;
  });

  return <instancedMesh ref={mesh} args={[figure, cloth, capacity]} frustumCulled={false} />;
}
