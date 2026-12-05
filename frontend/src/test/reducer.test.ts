import type { Snapshot, StreamMessage } from '@/live/messages';
import { parseMessage } from '@/live/parse';
import { reduce } from '@/live/reducer';
import { MAX_DECISIONS, MAX_QUEUE_POINTS, initialLiveState, type LiveState } from '@/live/state';
import { useLive } from '@/live/store';

import { raw } from './messages';

function message(value: unknown): StreamMessage {
  const result = parseMessage(JSON.stringify(value));
  if (!result.ok) throw new Error(result.detail);
  return result.message;
}

const snapshot = (t: number) => message({ ...raw.snapshot, t }) as Snapshot;

const play = (messages: readonly StreamMessage[], from: LiveState = initialLiveState) =>
  messages.reduce((state, m, i) => reduce(state, m, i * 100), from);

describe('live store reducer', () => {
  it('keeps the two newest frames and ignores late ones', () => {
    const state = play([snapshot(1), snapshot(2), snapshot(2), snapshot(1)]);
    expect(state.previous?.snapshot.t).toBe(1);
    expect(state.current).toMatchObject({ receivedAt: 100, snapshot: { t: 2 } });
    expect(state.status).toBe('RUNNING');
  });

  it('never changes the state it was given', () => {
    const before = play([snapshot(1), message(raw.decision)]);
    const copy = structuredClone(before);
    play([snapshot(9), message(raw.decision), message(raw.metrics), message(raw.incident)], before);
    expect(before).toEqual(copy);
  });

  it('caps every buffer', () => {
    const many = Array.from({ length: 150 }, (_, i) => i);
    const state = play([
      ...many.map((t) => message({ ...raw.decision, t })),
      ...many.map((t) => message({ ...raw.metrics, t: t * 10 })),
    ]);
    expect(state.decisions).toHaveLength(MAX_DECISIONS);
    expect(state.decisions[0]?.t).toBe(149); // newest first
    expect(new Set(state.decisions.map((d) => d.seq)).size).toBe(MAX_DECISIONS);
    expect(state.queues).toHaveLength(MAX_QUEUE_POINTS);
    expect(state.queues.at(-1)).toEqual({ t: 1490, queues: { J1: 4 } });
  });

  it('samples the KPI series instead of storing every frame', () => {
    const state = play([1, 2, 3, 6, 7, 11].map(snapshot));
    expect(state.kpis.map((p) => p.t)).toEqual([1, 6, 11]);
  });

  it('remembers what an incident was when later news leaves it out', () => {
    const state = play([
      message(raw.incident),
      message({ type: 'incident', t: 50, id: 1, state: 'cleared' }),
    ]);
    expect(state.incidents[1]).toMatchObject({ state: 'cleared', edge: 'eb_j2_u' });
  });

  it('records the end of the run', () => {
    const state = play([message(raw.status), message(raw.stopped)]);
    expect(state).toMatchObject({ status: 'FAILED', end: { error: 'Stopped by user' } });
  });

  it('is reset between runs', () => {
    useLive.getState().apply(snapshot(5), 0);
    useLive.getState().countRejected();
    expect(useLive.getState()).toMatchObject({ t: 5, rejected: 1 });
    useLive.getState().reset();
    expect(useLive.getState()).toMatchObject({ t: 0, rejected: 0, current: null });
  });
});
