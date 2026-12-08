/** Rising grey puffs above broken-down and crashed vehicles. Positions are fed in every frame. */
import { forwardRef, useImperativeHandle, useMemo, useRef } from 'react';
import { Matrix4, MeshBasicMaterial, SphereGeometry, type InstancedMesh } from 'three';

import { useDisposable } from '../resources';

const MAX_SOURCES = 12;
const PUFFS = 5;
const CYCLE_MS = 2200;

export interface SmokeHandle {
  begin(): void;
  add(x: number, z: number): void;
  end(now: number): void;
}

export const Smoke = forwardRef<SmokeHandle>(function Smoke(_, ref) {
  const mesh = useRef<InstancedMesh>(null);
  const sources = useRef<[number, number][]>([]);
  const matrix = useMemo(() => new Matrix4(), []);
  const [sphere, grey] = useDisposable(
    () =>
      [
        new SphereGeometry(1, 8, 6),
        new MeshBasicMaterial({
          color: '#9aa0a8',
          transparent: true,
          opacity: 0.45,
          depthWrite: false,
        }),
      ] as const,
    [],
  );

  useImperativeHandle(ref, () => ({
    begin: () => {
      sources.current.length = 0;
    },
    add: (x, z) => {
      if (sources.current.length < MAX_SOURCES) sources.current.push([x, z]);
    },
    end: (now) => {
      const target = mesh.current;
      if (!target) return;
      let n = 0;
      for (const [x, z] of sources.current) {
        for (let i = 0; i < PUFFS; i += 1) {
          const age = (now / CYCLE_MS + i / PUFFS) % 1; // 0 = just born, 1 = gone
          const size = 0.35 + age * 1.1;
          matrix.makeScale(size, size, size).setPosition(x + age * 1.2, 2 + age * 6, z);
          target.setMatrixAt(n++, matrix);
        }
      }
      target.count = n;
      target.instanceMatrix.needsUpdate = true;
    },
  }));

  return (
    <instancedMesh
      ref={mesh}
      args={[sphere, grey, MAX_SOURCES * PUFFS]}
      count={0}
      frustumCulled={false}
    />
  );
});
