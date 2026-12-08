/** Tells the page which patch of road is on screen, so live accidents can favour it. */
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';

const EVERY_MS = 3000;

export type OnView = (view: { x: number; y: number; radius: number }) => void;

export function ViewReport({ onView }: { onView: OnView }) {
  const last = useRef(0);
  useFrame(({ camera, controls }) => {
    const now = performance.now();
    const target = (controls as { target?: { x: number; y: number; z: number } } | null)?.target;
    if (!target || now - last.current < EVERY_MS) return;
    last.current = now;
    const distance = Math.hypot(
      camera.position.x - target.x,
      camera.position.y - target.y,
      camera.position.z - target.z,
    );
    // scene z is minus SUMO y; about half the viewing distance is well on screen
    const radius = Math.min(2000, Math.max(25, distance * 0.55));
    onView({ x: target.x, y: -target.z, radius });
  });
  return null;
}
