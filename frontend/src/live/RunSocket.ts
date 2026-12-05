/** One run's WebSocket with automatic reconnect. Free of React so it can be tested on its own. */
import { parseMessage } from './parse';
import type { StreamMessage } from './messages';
import type { Connection } from './store';

export const BACKOFF_MS = [1000, 2000, 4000, 8000, 15000] as const;
export const CLOSE_UNAUTHORISED = 4401;
export const CLOSE_NOT_FOUND = 4404;

/** Delay before reconnect attempt number `attempt` (0-based): 1, 2, 4, 8, then 15 s. */
export function backoffMs(attempt: number): number {
  return BACKOFF_MS[Math.min(attempt, BACKOFF_MS.length - 1)] ?? 15000;
}

export interface SocketLike {
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  close: (code?: number) => void;
}

export interface SocketHandlers {
  onMessage: (message: StreamMessage) => void;
  onConnection: (connection: Connection, note?: string) => void;
  onRejected: (detail: string) => void;
  onUnauthorized: () => void;
}

export class RunSocket {
  private socket: SocketLike | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private attempt = 0;
  private finished = false; // run_end seen, refused, or closed by us

  constructor(
    /** Evaluated on every attempt, so a renewed token is picked up. */
    private readonly url: () => string,
    private readonly handlers: SocketHandlers,
    private readonly create: (url: string) => SocketLike = (url) => new WebSocket(url),
  ) {}

  start(): void {
    this.finished = false;
    this.connect();
  }

  /** Close for good (the page is leaving): no events are delivered afterwards. */
  close(): void {
    this.finished = true;
    clearTimeout(this.timer);
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = socket.onmessage = socket.onclose = null;
      socket.close(1000);
    }
  }

  private connect(): void {
    const socket = this.create(this.url());
    this.socket = socket;
    socket.onopen = () => {
      this.handlers.onConnection('open');
    };
    socket.onmessage = (event) => {
      this.receive(String(event.data));
    };
    socket.onclose = (event) => {
      this.closed(event.code);
    };
  }

  private receive(text: string): void {
    const result = parseMessage(text);
    if (!result.ok) {
      this.handlers.onRejected(result.detail);
      return;
    }
    // reset the backoff only once data flows: an accept-then-close loop must still slow down
    this.attempt = 0;
    if (result.message.type === 'run_end') {
      this.finished = true;
      this.handlers.onMessage(result.message);
      this.handlers.onConnection('ended');
      return;
    }
    this.handlers.onMessage(result.message);
  }

  private closed(code: number): void {
    this.socket = null;
    if (this.finished) return;
    if (code === CLOSE_UNAUTHORISED) {
      this.finished = true;
      this.handlers.onConnection('refused', 'Your session has expired. Sign in again.');
      this.handlers.onUnauthorized();
      return;
    }
    if (code === CLOSE_NOT_FOUND) {
      this.finished = true;
      this.handlers.onConnection('refused', 'This run does not exist.');
      return;
    }
    const delay = backoffMs(this.attempt);
    this.attempt += 1;
    this.handlers.onConnection(
      'reconnecting',
      `Connection lost. Reconnecting in ${delay / 1000} s (attempt ${this.attempt}).`,
    );
    this.timer = setTimeout(() => {
      this.connect();
    }, delay);
  }
}
