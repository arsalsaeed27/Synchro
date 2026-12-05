import type { CurrentIncident } from '@/live/incidents';
import { AUTO_FOCUS_KEY, decideFocus, loadAutoFocus, saveAutoFocus } from '@/navigation/autoFocus';
import { useNavigation } from '@/navigation/store';
import { mapCamera, viewMemory, viewpoint, zoomed } from '@/navigation/viewpoint';
import { projector, type XY } from '@/map/geometry';

const spot = (direction: XY, radius = 30) => ({ centre: [100, 200] as XY, direction, radius });

describe('3D viewpoint', () => {
  it.each([[[1, 0]], [[0, 1]], [[-1, 0]], [[0, -1]], [[0.6, 0.8]]] as const)(
    'looks down at an angle from the south side for a road heading %o',
    (direction) => {
      const { position, target } = viewpoint(spot(direction));
      expect(target).toEqual([100, 1, -200]);
      const [x, y, z] = position;
      const ground = Math.hypot(x - 100, z + 200);
      expect((Math.atan2(y, ground) * 180) / Math.PI).toBeCloseTo(42);
      expect(Math.hypot(ground, y)).toBeCloseTo(72); // 2.4 radii away
      expect(z).toBeGreaterThanOrEqual(target[2]); // south is +z: north stays up
      expect(ground).toBeGreaterThan(40);
    },
  );

  it('is off the axis of the road, and its distance stays within limits', () => {
    const { position } = viewpoint(spot([1, 0]));
    expect(Math.abs(position[0] - 100)).toBeGreaterThan(5);
    expect(Math.abs(position[2] + 200)).toBeGreaterThan(5);
    const distance = (radius: number) => {
      const pose = viewpoint(spot([1, 0], radius));
      return Math.hypot(pose.position[0] - 100, pose.position[1], pose.position[2] + 200);
    };
    expect(distance(1)).toBeCloseTo(45);
    expect(distance(10_000)).toBeCloseTo(420);
  });
});

describe('2D camera', () => {
  const bounds = [0, 0, 1000, 500];

  it('centres the spot and zooms to its size', () => {
    const camera = mapCamera(bounds, { centre: [300, 400], radius: 50 }, 800, 600);
    const [px, py] = projector(bounds)(300, 400);
    expect(px * camera.scale + camera.x).toBeCloseTo(400);
    expect(py * camera.scale + camera.y).toBeCloseTo(300);
    expect(camera.scale).toBeCloseTo(5);
  });

  it('zooms about the middle, within limits', () => {
    const camera = { scale: 2, x: 100, y: 50 };
    const nearer = zoomed(camera, 1.5, 800, 600);
    expect((400 - nearer.x) / nearer.scale).toBeCloseTo((400 - camera.x) / camera.scale);
    expect(zoomed(camera, 100, 800, 600).scale).toBe(12);
    expect(zoomed(camera, 0.001, 800, 600).scale).toBe(0.2);
  });
});

describe('previous view', () => {
  it('restores the view from before the last jump, once', () => {
    const memory = viewMemory<string>();
    expect(memory.has()).toBe(false);
    expect(memory.restore()).toBeNull();
    memory.remember('start');
    memory.remember('junction');
    expect(memory.restore()).toBe('junction');
    expect(memory.restore()).toBeNull();
  });

  it('selects the incident asked for and numbers every request', () => {
    const { go, reset } = useNavigation.getState();
    reset();
    go({ kind: 'incident', id: 4 });
    const first = useNavigation.getState().command?.seq ?? 0;
    expect(useNavigation.getState().selected).toBe(4);
    go({ kind: 'zoom', factor: 0.8 });
    expect(useNavigation.getState().selected).toBe(4);
    go({ kind: 'back' });
    expect(useNavigation.getState()).toMatchObject({ selected: null });
    expect(useNavigation.getState().command?.seq).toBeGreaterThan(first + 1);
    reset();
    expect(useNavigation.getState().command).toBeNull();
  });
});

const incident = (id: number, state: 'active' | 'pending' = 'active'): CurrentIncident => ({
  id,
  type: 'LANE_CLOSURE',
  edge: 'e',
  state,
});
const decide = (
  seen: ReadonlySet<number> | null,
  incidents: CurrentIncident[],
  extra: { enabled?: boolean; dragging?: boolean; locatable?: boolean } = {},
) =>
  decideFocus({
    seen,
    incidents,
    enabled: extra.enabled ?? true,
    dragging: extra.dragging ?? false,
    locatable: () => extra.locatable ?? true,
  });

describe('auto-focus', () => {
  it('does not jump to incidents that were running when the view opened', () => {
    expect(decide(null, [incident(1)])).toEqual({ seen: new Set([1]), focus: null });
  });

  it('offers a new incident exactly once', () => {
    const first = decide(new Set(), [incident(2)]);
    expect(first.focus).toBe(2);
    expect(decide(first.seen, [incident(2)]).focus).toBeNull();
  });

  it('waits until a scheduled incident is applied', () => {
    const waiting = decide(new Set(), [incident(3, 'pending')]);
    expect(waiting.focus).toBeNull();
    expect(decide(waiting.seen, [incident(3)]).focus).toBe(3);
  });

  it('waits for an ambulance to appear before going to it', () => {
    const waiting = decide(new Set(), [incident(4)], { locatable: false });
    expect(waiting).toEqual({ seen: new Set(), focus: null });
    expect(decide(waiting.seen, [incident(4)]).focus).toBe(4);
  });

  it.each([
    ['the user is dragging', { dragging: true }],
    ['the toggle is off', { enabled: false }],
  ])('never moves the camera while %s, nor later', (_name, extra) => {
    const decision = decide(new Set(), [incident(5)], extra);
    expect(decision.focus).toBeNull();
    expect(decide(decision.seen, [incident(5)]).focus).toBeNull();
  });
});

describe('auto-focus toggle', () => {
  it('is on until turned off, and remembered', () => {
    const data = new Map<string, string>();
    const store = () => ({
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => void data.set(key, value),
    });
    expect(loadAutoFocus(store)).toBe(true);
    saveAutoFocus(false, store);
    expect(data.get(AUTO_FOCUS_KEY)).toBe('off');
    expect(loadAutoFocus(store)).toBe(false);
    saveAutoFocus(true, store);
    expect(loadAutoFocus(store)).toBe(true);
  });

  it('survives blocked storage', () => {
    const blocked = () => {
      throw new Error('SecurityError');
    };
    expect(loadAutoFocus(blocked)).toBe(true);
    expect(() => {
      saveAutoFocus(false, blocked);
    }).not.toThrow();
  });
});
