import { vi } from 'vitest';

import { RunSocket, backoffMs } from '@/live/RunSocket';

import { FakeSocket } from './fakeSocket';
import { raw } from './messages';

function open() {
  const handlers = {
    onMessage: vi.fn(),
    onConnection: vi.fn(),
    onRejected: vi.fn(),
    onUnauthorized: vi.fn(),
  };
  const socket = new RunSocket(
    () => 'ws://x/ws/runs/1',
    handlers,
    (url) => new FakeSocket(url),
  );
  socket.start();
  return { socket, handlers };
}

beforeEach(() => {
  FakeSocket.all = [];
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe('reconnect', () => {
  it('backs off 1, 2, 4, 8 and then at most 15 seconds', () => {
    expect([0, 1, 2, 3, 4, 5, 20].map(backoffMs)).toEqual([
      1000, 2000, 4000, 8000, 15000, 15000, 15000,
    ]);
    open();
    for (const delay of [1000, 2000, 4000]) {
      const opened = FakeSocket.all.length;
      FakeSocket.last.drop();
      vi.advanceTimersByTime(delay - 1);
      expect(FakeSocket.all).toHaveLength(opened);
      vi.advanceTimersByTime(1);
      expect(FakeSocket.all).toHaveLength(opened + 1);
    }
  });

  it('says that it is reconnecting and starts over once data flows', () => {
    const { handlers } = open();
    FakeSocket.last.drop(1012); // the API is restarting
    expect(handlers.onConnection).toHaveBeenLastCalledWith(
      'reconnecting',
      expect.stringContaining('1 s'),
    );
    vi.advanceTimersByTime(1000);
    FakeSocket.last.drop();
    vi.advanceTimersByTime(2000);
    FakeSocket.last.open();
    FakeSocket.last.send(raw.status);
    FakeSocket.last.drop();
    expect(handlers.onConnection).toHaveBeenLastCalledWith(
      'reconnecting',
      expect.stringContaining('1 s'),
    );
  });

  it('stops after run_end', () => {
    const { handlers } = open();
    FakeSocket.last.send(raw.stopped);
    FakeSocket.last.drop(1000);
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(1);
    expect(handlers.onConnection).toHaveBeenLastCalledWith('ended');
  });

  it('reconnects after a normal close that came without run_end', () => {
    open();
    FakeSocket.last.drop(1000);
    vi.advanceTimersByTime(1000);
    expect(FakeSocket.all).toHaveLength(2);
  });

  it.each([
    [4401, 1],
    [4404, 0],
  ])('does not retry after close code %i', (code, signOuts) => {
    const { handlers } = open();
    FakeSocket.last.drop(code);
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(1);
    expect(handlers.onConnection).toHaveBeenLastCalledWith('refused', expect.any(String));
    expect(handlers.onUnauthorized).toHaveBeenCalledTimes(signOuts);
  });

  it('closes cleanly: no reconnect and no late events', () => {
    const { socket, handlers } = open();
    const first = FakeSocket.last;
    socket.close();
    expect(first.closedWith).toBe(1000);
    first.send(raw.status);
    first.drop();
    vi.advanceTimersByTime(60_000);
    expect(handlers.onMessage).not.toHaveBeenCalled();
    expect(FakeSocket.all).toHaveLength(1);
  });

  it('cancels a pending retry when closed', () => {
    const { socket } = open();
    FakeSocket.last.drop();
    socket.close();
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(1);
  });

  it('skips a malformed message and carries on', () => {
    const { handlers } = open();
    FakeSocket.last.send({ type: 'status' });
    FakeSocket.last.send(raw.status);
    expect(handlers.onRejected).toHaveBeenCalledTimes(1);
    expect(handlers.onMessage).toHaveBeenCalledTimes(1);
  });
});
