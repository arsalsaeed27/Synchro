import { displayStatus, runPath } from '@/lib/runStatus';

describe('run status', () => {
  it('shows a FAILED run that the user stopped as Stopped', () => {
    expect(displayStatus({ status: 'FAILED', error_message: 'Stopped by user' })).toEqual({
      label: 'Stopped',
      tone: 'neutral',
    });
  });

  it.each([
    [{ status: 'FAILED', error_message: 'Interrupted: the API was restarted' }, 'Failed'],
    [{ status: 'FAILED', error_message: null }, 'Failed'],
    [{ status: 'QUEUED' }, 'Queued'],
    [{ status: 'RUNNING', paused: false }, 'Running'],
    [{ status: 'RUNNING', paused: true }, 'Paused'],
    [{ status: 'COMPLETED' }, 'Completed'],
  ] as const)('maps %o to %s', (run, label) => {
    expect(displayStatus(run).label).toBe(label);
  });

  it('links live runs to the monitor and finished ones to results', () => {
    expect(runPath({ id: 3, status: 'RUNNING' })).toBe('/runs/3');
    expect(runPath({ id: 3, status: 'FAILED' })).toBe('/results/3');
  });
});
