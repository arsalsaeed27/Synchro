/**
 * The login page's slow pan: the camera slides sideways, left first, then right, and back. Only its
 * position moves, never its angle, so there is no zoom and no tilt.
 */

export const PAN_PERIOD_SEC = 60; // one full swing: left, back across to the right, home
export const PAN_REACH_M = 18;

type Triple = readonly [number, number, number];

/** Metres to the right of the starting view; a sine, so it eases at both ends and never jumps. */
export const panOffset = (seconds: number): number =>
  -PAN_REACH_M * Math.sin((2 * Math.PI * seconds) / PAN_PERIOD_SEC);

/** Where the camera is after `seconds`. `right` is the screen's right on the ground (x, z). */
export function cameraAt(
  home: Triple,
  right: readonly [number, number],
  seconds: number,
  still: boolean,
): [number, number, number] {
  const offset = still ? 0 : panOffset(seconds);
  return [home[0] + right[0] * offset, home[1], home[2] + right[1] * offset];
}

export function prefersReducedMotion(): boolean {
  return (
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}
