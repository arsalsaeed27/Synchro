/**
 * SUMO to Three.js. SUMO is x east, y north, metres; Three.js here is x east, y UP, z SOUTH.
 * So (x, y) maps to (x, height, -y): a rotation about the x axis, not a mirror, which keeps
 * handedness and therefore left-hand driving.
 */

export type Vec3 = [number, number, number];

export function toScene(x: number, y: number, height = 0): Vec3 {
  return [x, height, -y];
}

/**
 * Rotation about the up axis for a model whose nose points to -z (north). SUMO angles are degrees
 * clockwise from north; Three.js turns counter-clockwise seen from above, hence the minus.
 */
export function headingToRotationY(angleDeg: number): number {
  return (-angleDeg * Math.PI) / 180;
}

/** Unit vector, in scene x/z, in which something with this SUMO angle is travelling. */
export function forwardInScene(angleDeg: number): readonly [number, number] {
  const radians = (angleDeg * Math.PI) / 180;
  return [Math.sin(radians), -Math.cos(radians)];
}
