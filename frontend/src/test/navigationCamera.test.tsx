/** From a request or a new incident to what the 3D camera is asked to do. */
import { act, renderHook } from '@testing-library/react';

import type { CurrentIncident } from '@/live/incidents';
import { parseMessage } from '@/live/parse';
import { useLive } from '@/live/store';
import { buildPlaces } from '@/navigation/places';
import { useNavigation } from '@/navigation/store';
import { viewpoint } from '@/navigation/viewpoint';
import { overviewPose } from '@/three/cameraPresets';
import { isReplay } from '@/three/cameraRequest';
import { useNavigationCamera } from '@/three/useNavigationCamera';

import { raw } from './messages';
import { realGeometry } from './networks';

const town = realGeometry('synchro_town');

const incident = (id: number, type = 'LANE_CLOSURE'): CurrentIncident => ({
  id,
  type,
  edge: 'eb_p2_j2',
  state: 'active',
  lane: 1,
});

function ambulanceArrives() {
  const parsed = parseMessage(
    JSON.stringify({ ...raw.snapshot, vehicles: [['a', 500, 306, 90, 'ambulance', 10, false]] }),
  );
  if (!parsed.ok) throw new Error(parsed.detail);
  useLive.getState().apply(parsed.message, 0);
}

beforeEach(() => {
  vi.useFakeTimers();
  useNavigation.getState().reset();
  useNavigation.setState({ autoFocus: true });
  useLive.getState().reset();
});
afterEach(() => {
  vi.useRealTimers();
});

const open = (incidents: CurrentIncident[] = [], ready = true) =>
  renderHook(
    (props: { incidents: CurrentIncident[]; ready: boolean }) =>
      useNavigationCamera(town, props.incidents, props.ready),
    { initialProps: { incidents, ready } },
  );

const action = (hook: ReturnType<typeof open>) => hook.result.current.request?.action;

describe('3D camera requests', () => {
  it('knows a request that a rebuilt canvas found already there', () => {
    const request = { seq: 1, action: { kind: 'back' } } as const;
    expect(isReplay(request, 1)).toBe(true); // even the very first request
    expect(isReplay(request, undefined)).toBe(false); // a new view's first request
    expect(isReplay({ ...request, seq: 2 }, 1)).toBe(false);
  });

  it('flies to a place and turns the preset buttons off', () => {
    const hook = open();
    const school = buildPlaces(town).find((p) => p.kind === 'school');
    if (!school) throw new Error('school');
    act(() => {
      useNavigation.getState().go({ kind: 'place', place: school });
    });
    expect(action(hook)).toEqual({ kind: 'pose', pose: viewpoint(school) });
    expect(hook.result.current.preset).toBeNull();

    const overview = buildPlaces(town)[0];
    if (!overview) throw new Error('overview');
    act(() => {
      useNavigation.getState().go({ kind: 'place', place: overview });
    });
    expect(action(hook)).toEqual({ kind: 'pose', pose: overviewPose(town) });
  });

  it('passes back and zoom on', () => {
    const hook = open();
    act(() => {
      useNavigation.getState().go({ kind: 'back' });
    });
    expect(action(hook)).toEqual({ kind: 'back' });
    act(() => {
      useNavigation.getState().go({ kind: 'zoom', factor: 0.75 });
    });
    expect(action(hook)).toEqual({ kind: 'zoom', factor: 0.75 });
  });
});

describe('auto-focus in the 3D view', () => {
  it('leaves incidents that were already there, even if their list loads late', () => {
    const hook = open([], false);
    hook.rerender({ incidents: [incident(1)], ready: true });
    expect(hook.result.current.request).toBeNull();
  });

  it('flies once to a new incident and selects it', () => {
    const hook = open();
    hook.rerender({ incidents: [incident(2)], ready: true });
    expect(action(hook)?.kind).toBe('pose');
    expect(useNavigation.getState().selected).toBe(2);
    const first = hook.result.current.request?.seq;
    hook.rerender({ incidents: [incident(2)], ready: true });
    expect(hook.result.current.request?.seq).toBe(first);
  });

  it('does not move while the user is dragging, nor afterwards', () => {
    const hook = open();
    hook.result.current.interaction.dragging = true;
    hook.rerender({ incidents: [incident(3)], ready: true });
    hook.result.current.interaction.dragging = false;
    hook.rerender({ incidents: [incident(3)], ready: true });
    expect(hook.result.current.request).toBeNull();
  });

  it('does not move when switched off', () => {
    useNavigation.setState({ autoFocus: false });
    const hook = open();
    hook.rerender({ incidents: [incident(4)], ready: true });
    expect(hook.result.current.request).toBeNull();
  });

  it('uses the follow preset for an ambulance, once the vehicle appears', () => {
    const hook = open();
    hook.rerender({ incidents: [incident(5, 'EMERGENCY_VEHICLE')], ready: true });
    expect(hook.result.current.request).toBeNull();
    act(() => {
      ambulanceArrives();
      vi.advanceTimersByTime(400);
    });
    expect(action(hook)).toMatchObject({ kind: 'preset', preset: 'follow' });
    expect(hook.result.current.preset).toBe('follow');
  });
});
