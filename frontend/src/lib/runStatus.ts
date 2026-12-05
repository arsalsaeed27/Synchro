/** How a run's stored status is shown to people. */
import type { RunStatus } from '@/api/types';

/** The backend stores a stopped run as FAILED with exactly this message. */
export const STOPPED_MESSAGE = 'Stopped by user';

export type Tone = 'good' | 'bad' | 'info' | 'neutral';

export interface DisplayStatus {
  readonly label: 'Queued' | 'Running' | 'Paused' | 'Completed' | 'Stopped' | 'Failed';
  readonly tone: Tone;
}

export function displayStatus(run: {
  readonly status: RunStatus;
  readonly paused?: boolean;
  readonly error_message?: string | null | undefined;
}): DisplayStatus {
  switch (run.status) {
    case 'QUEUED':
      return { label: 'Queued', tone: 'info' };
    case 'RUNNING':
      return run.paused ? { label: 'Paused', tone: 'neutral' } : { label: 'Running', tone: 'info' };
    case 'COMPLETED':
      return { label: 'Completed', tone: 'good' };
    case 'FAILED':
      return run.error_message === STOPPED_MESSAGE
        ? { label: 'Stopped', tone: 'neutral' }
        : { label: 'Failed', tone: 'bad' };
  }
}

/** Where a run is best looked at: live while it is going, results afterwards. */
export const runPath = (run: { readonly id: number; readonly status: RunStatus }): string =>
  run.status === 'QUEUED' || run.status === 'RUNNING' ? `/runs/${run.id}` : `/results/${run.id}`;
