/** Camera targets for places and incidents, in 3D and in 2D, and the memory of "where I was". */
import { projector, type XY } from '@/map/geometry';
import type { Pose } from '@/three/cameraPresets';
import { toScene } from '@/three/coords';
import { unit } from '@/three/scene/planar';

export interface Spot {
  readonly centre: XY;
  readonly direction: XY;
  readonly radius: number;
}

export const ELEVATION_DEG = 42;
export const OFF_AXIS_DEG = 35;
const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/**
 * An angled view of a spot: from above and 35 degrees off the road's axis, so that the road runs
 * into the distance and its surroundings show. Always from the southern side, so that north stays
 * "up" as on the map.
 */
export function viewpoint(spot: Spot): Pose {
  const distance = clamp(spot.radius * 2.4, 45, 420);
  const [dx, dy] = unit(spot.direction);
  const turn = (OFF_AXIS_DEG * Math.PI) / 180;
  const x = dx * Math.cos(turn) - dy * Math.sin(turn);
  const y = dx * Math.sin(turn) + dy * Math.cos(turn);
  const south = -Math.abs(y);
  const elevation = (ELEVATION_DEG * Math.PI) / 180;
  const ground = distance * Math.cos(elevation);
  return {
    position: toScene(
      spot.centre[0] + x * ground,
      spot.centre[1] + south * ground,
      distance * Math.sin(elevation),
    ),
    target: toScene(spot.centre[0], spot.centre[1], 1),
  };
}

/** The 2D camera: stage scale and offset in pixels. */
export interface MapCamera {
  readonly scale: number;
  readonly x: number;
  readonly y: number;
}

export const MAP_SCALE_RANGE = [0.2, 12] as const;

/** Centre the spot and zoom until its radius fills the smaller side of the view. */
export function mapCamera(
  bounds: readonly number[],
  spot: Pick<Spot, 'centre' | 'radius'>,
  width: number,
  height: number,
): MapCamera {
  const [px, py] = projector(bounds)(...spot.centre);
  const scale = clamp(Math.min(width, height) / (2.4 * spot.radius), ...MAP_SCALE_RANGE);
  return { scale, x: width / 2 - px * scale, y: height / 2 - py * scale };
}

/** Zoom about the middle of the view. */
export function zoomed(
  camera: MapCamera,
  factor: number,
  width: number,
  height: number,
): MapCamera {
  const scale = clamp(camera.scale * factor, ...MAP_SCALE_RANGE);
  const k = scale / camera.scale;
  return {
    scale,
    x: width / 2 - (width / 2 - camera.x) * k,
    y: height / 2 - (height / 2 - camera.y) * k,
  };
}

/** One step of "back". */
export interface ViewMemory<T> {
  remember: (view: T) => void;
  /** The view from before the last jump, once; null if there is none. */
  restore: () => T | null;
  has: () => boolean;
}

export function viewMemory<T>(): ViewMemory<T> {
  let saved: T | null = null;
  return {
    remember: (view) => {
      saved = view;
    },
    restore: () => {
      const view = saved;
      saved = null;
      return view;
    },
    has: () => saved !== null,
  };
}
