import { changePct, comparable, compareSummaries, formatChange, verdict } from '@/lib/compare';

import { run, summary } from './fixtures';

describe('compare', () => {
  it('computes the change against the base like the backend', () => {
    expect(changePct(25, 50)).toBe(-50);
    expect(changePct(61.54, 56.24)).toBe(9.42);
    expect(changePct(0, 0)).toBe(0);
    expect(changePct(3, 0)).toBeNull();
  });

  it('knows which direction is good', () => {
    expect(verdict(25, 50, true)).toBe('better'); // lower wait
    expect(verdict(60, 50, true)).toBe('worse');
    expect(verdict(60, 50, false)).toBe('better'); // higher throughput
    expect(verdict(50, 50, false)).toBe('same');
  });

  it('builds one row per metric', () => {
    const rows = compareSummaries(summary, {
      ...summary,
      avg_waiting_time_sec: 20,
      throughput_veh: 2500,
    });
    expect(rows.find((r) => r.metric.key === 'avg_waiting_time_sec')).toMatchObject({
      change: -60,
      verdict: 'better',
    });
    expect(rows.find((r) => r.metric.key === 'throughput_veh')).toMatchObject({
      change: 25,
      verdict: 'better',
    });
    expect(formatChange(25)).toBe('+25.0 %');
    expect(formatChange(null)).toBe('n/a');
  });

  it('only pairs completed runs of the same scenario', () => {
    const other = { ...run, id: 12 };
    expect(comparable(run, other)).toBe(true);
    expect(comparable(run, run)).toBe(false);
    expect(comparable(run, { ...other, scenario_id: 7 })).toBe(false);
    expect(comparable(run, { ...other, status: 'FAILED', summary: null })).toBe(false);
  });
});
