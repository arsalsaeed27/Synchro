import { vi } from 'vitest';

import {
  availablePresets,
  followOffset,
  junctionPose,
  nextJunction,
  overviewPose,
  resolvePreset,
  signalisedJunctions,
  streetPose,
} from '@/three/cameraPresets';
import { QUALITY, QUALITY_KEY, loadQuality, saveQuality } from '@/three/quality';
import { liveResources } from '@/three/resources';
import { NO_WEBGL, webglUnavailable } from '@/three/webgl';

import { NETWORKS, realGeometry } from './networks';

describe('camera presets', () => {
  it('offers follow only while an ambulance is on the road', () => {
    expect(availablePresets(false)).toEqual(['overview', 'street', 'junction']);
    expect(availablePresets(true)).toContain('follow');
    expect(resolvePreset('follow', true)).toBe('follow');
    expect(resolvePreset('follow', false)).toBe('overview');
    expect(resolvePreset('street', false)).toBe('street');
  });

  it('cycles through the signalised junctions, west to east', () => {
    const junctions = signalisedJunctions(realGeometry('murree_road'));
    expect(junctions).toHaveLength(4);
    const xs = junctions.map((j) => j.centre[0]);
    expect(xs).toEqual([...xs].sort((a, b) => a - b));
    expect([0, 1, 2, 3].map((i) => nextJunction(i, 4))).toEqual([1, 2, 3, 0]);
    expect(nextJunction(0, 0)).toBe(0);
  });

  it.each(NETWORKS)('keeps every camera of %s above ground, looking north or east', (name) => {
    const geometry = realGeometry(name);
    const poses = [
      overviewPose(geometry),
      streetPose(geometry),
      ...signalisedJunctions(geometry).map(junctionPose),
    ];
    for (const { position, target } of poses) {
      expect(position[1]).toBeGreaterThan(target[1] + 3);
      expect([...position, ...target].every(Number.isFinite)).toBe(true);
    }
    // the overview stands south of what it looks at (+z), so north is up as in the 2D view
    expect(overviewPose(geometry).position[2]).toBeGreaterThan(overviewPose(geometry).target[2]);
  });

  it.each(NETWORKS)('shows the whole of %s from the overview', (name) => {
    const geometry = realGeometry(name);
    const { position, target } = overviewPose(geometry);
    const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
    // project each corner into a 42 degree, 16:9 camera and require it inside the picture
    const eye = position;
    const forward = [0, target[1] - eye[1], target[2] - eye[2]] as const;
    const norm = Math.hypot(forward[1], forward[2]);
    const [fy, fz] = [forward[1] / norm, forward[2] / norm];
    const tan = Math.tan((21 * Math.PI) / 180);
    for (const x of [minX, maxX]) {
      for (const y of [minY, maxY]) {
        const [dx, dy, dz] = [x - eye[0], -eye[1], -y - eye[2]];
        const depth = dy * fy + dz * fz;
        const up = dy * -fz + dz * fy;
        expect(Math.abs(dx / (depth * tan * (16 / 9)))).toBeLessThan(1);
        expect(Math.abs(up / (depth * tan))).toBeLessThan(1);
      }
    }
  });

  it.each(NETWORKS)('frames every signal of %s from the overview', (name) => {
    const geometry = realGeometry(name);
    const { position, target } = overviewPose(geometry);
    const distance = Math.hypot(position[1] - target[1], position[2] - target[2]);
    // half the width seen at that distance: 42 degree vertical field of view, 16:9 canvas
    const half = distance * Math.tan((21 * Math.PI) / 180) * (16 / 9);
    for (const junction of signalisedJunctions(geometry)) {
      expect(Math.abs(junction.centre[0] - target[0])).toBeLessThan(half);
    }
  });

  it('puts the follow camera behind the ambulance', () => {
    expect(followOffset([1, 0])).toEqual([-26, 12, -0]);
  });
});

const memory = () => {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    data,
  };
};

describe('quality setting', () => {
  it('is High until chosen otherwise, and remembered', () => {
    const store = memory();
    expect(loadQuality(() => store)).toBe('high');
    saveQuality('low', () => store);
    expect(store.data.get(QUALITY_KEY)).toBe('low');
    expect(loadQuality(() => store)).toBe('low');
  });

  it('ignores nonsense and survives blocked storage', () => {
    const store = memory();
    store.setItem(QUALITY_KEY, 'ultra');
    expect(loadQuality(() => store)).toBe('high');
    const blocked = () => {
      throw new Error('SecurityError');
    };
    expect(loadQuality(blocked)).toBe('high');
    expect(() => {
      saveQuality('low', blocked);
    }).not.toThrow();
  });

  it('makes Low cheaper in every respect', () => {
    expect(QUALITY.low).toMatchObject({ shadows: false, detail: false });
    expect(QUALITY.low.density).toBeLessThan(QUALITY.high.density);
    expect(QUALITY.low.maxPixelRatio).toBeLessThan(QUALITY.high.maxPixelRatio);
    expect(liveResources()).toBe(0);
  });
});

describe('WebGL fallback decision', () => {
  it('allows 3D when a context can be made, and gives that context back', () => {
    const lose = vi.fn();
    const context = { getExtension: () => ({ loseContext: lose }) };
    expect(webglUnavailable(() => ({ getContext: () => context }))).toBeNull();
    expect(lose).toHaveBeenCalled();
  });

  it('accepts WebGL 1 when 2 is missing', () => {
    expect(webglUnavailable(() => ({ getContext: (k) => (k === 'webgl' ? {} : null) }))).toBeNull();
  });

  it.each([
    ['there is no context', () => ({ getContext: () => null })],
    [
      'asking throws',
      () => ({
        getContext: () => {
          throw new Error('blocked');
        },
      }),
    ],
  ])('refuses when %s', (_name, create) => {
    expect(webglUnavailable(create)).toBe(NO_WEBGL);
  });
});
