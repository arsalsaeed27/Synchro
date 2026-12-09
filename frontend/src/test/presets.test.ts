import { describe, expect, it } from 'vitest';

import { PRESETS } from '@/lib/scenarioPresets';
import { emptyDraft } from '@/lib/scenarioForm';

describe('scenario presets', () => {
  it('only set timing and demand, and fit the longest allowed run', () => {
    for (const p of PRESETS) {
      expect(Object.keys(p).sort()).toEqual(
        ['demand', 'durationSec', 'id', 'label', 'note', 'startTime'].sort(),
      );
      expect(p.durationSec).toBeLessThanOrEqual(7200);
    }
    expect(PRESETS.map((p) => p.label)).toEqual([
      'Morning rush',
      'School dismissal',
      'Office departure',
      'Night',
    ]);
    expect(emptyDraft.incidents).toEqual([]); // untouched by presets
  });
});
