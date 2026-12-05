/**
 * Values that change every frame, shared between the 3D components without React state.
 */

// SC: mutability — deliberately a mutable buffer, written by the vehicle loop and read by the
// camera and the ambulance effects in the same frame; scene data (layout, city) is readonly.
export interface Beacon {
  present: boolean;
  x: number;
  z: number;
  angle: number;
}

export const createBeacon = (): Beacon => ({ present: false, x: 0, z: 0, angle: 0 });
