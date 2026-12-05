/**
 * Development only: lets `npm run shots` read the renderer's counters to measure frames and to
 * check that GPU memory is freed. Not part of the production build's behaviour.
 */
import { useThree } from '@react-three/fiber';
import { useEffect } from 'react';

import { liveResources } from '../resources';

declare global {
  interface Window {
    __synchro3d?: {
      readonly mounted: boolean;
      memory: () => { geometries: number; textures: number; calls: number; triangles: number };
      resources: () => number;
      /** Camera position, for checking jumps and "back". */
      camera?: () => number[];
    };
  }
}

export function DebugHook() {
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera);
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    window.__synchro3d = {
      mounted: true,
      memory: () => ({
        ...gl.info.memory,
        calls: gl.info.render.calls,
        triangles: gl.info.render.triangles,
      }),
      resources: liveResources,
      camera: () => camera.position.toArray().map((v) => Math.round(v)),
    };
    return () => {
      // keep the resource counter readable after the view is gone
      window.__synchro3d = {
        mounted: false,
        memory: () => ({ geometries: 0, textures: 0, calls: 0, triangles: 0 }),
        resources: liveResources,
      };
    };
  }, [gl, camera]);
  return null;
}
