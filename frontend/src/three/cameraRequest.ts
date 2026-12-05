/** What the camera is asked to do. `seq` grows, so the same request twice moves twice. */
import type { Pose, PresetId } from './cameraPresets';

export type CameraAction =
  | { readonly kind: 'preset'; readonly preset: PresetId; readonly junction: number }
  | { readonly kind: 'pose'; readonly pose: Pose }
  | { readonly kind: 'back' }
  | { readonly kind: 'zoom'; readonly factor: number };

export interface CameraRequest {
  readonly seq: number;
  readonly action: CameraAction;
}

/** Whether the user is holding the camera right now (written by the controls). */
export interface Interaction {
  dragging: boolean;
}

/**
 * A request that already existed when this canvas was created (the canvas is rebuilt on a quality
 * change): it is shown again, but it is not a new jump, so there is nothing to go "back" from.
 */
export const isReplay = (request: CameraRequest, seqAtMount: number | undefined): boolean =>
  request.seq === seqAtMount;
