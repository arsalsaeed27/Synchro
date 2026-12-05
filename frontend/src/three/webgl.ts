/** Whether the 3D view can be used at all, and what to say when it cannot. */

export const NO_WEBGL =
  'This browser or computer cannot use WebGL, so the 3D view is unavailable. Showing 2D.';
export const CONTEXT_LOST = 'The 3D view lost its graphics context. Showing 2D instead.';
export const CRASHED = 'The 3D view could not be drawn. Showing 2D instead.';

interface CanvasLike {
  getContext: (kind: 'webgl2' | 'webgl') => unknown;
}

interface Releasable {
  getExtension?: (name: string) => { loseContext?: () => void } | null;
}

/** The reason 3D is unavailable, or null when it works. */
export function webglUnavailable(
  createCanvas: () => CanvasLike = () => document.createElement('canvas'),
): string | null {
  try {
    const canvas = createCanvas();
    const context = (canvas.getContext('webgl2') ??
      canvas.getContext('webgl')) as Releasable | null;
    if (!context) return NO_WEBGL;
    // browsers allow only a few live contexts: give this test one back
    context.getExtension?.('WEBGL_lose_context')?.loseContext?.();
    return null;
  } catch {
    return NO_WEBGL;
  }
}
