/** "Weather: Rain from 08:20, clears 08:50": the run's weather in words. */
import type { Run } from '@/api/types';

import { wallClock } from './clock';

export function weatherText(
  run: Pick<Run, 'start_time' | 'duration_sec' | 'weather_periods'>,
): string {
  if (run.weather_periods.length === 0) return 'Weather: Clear';
  const parts = run.weather_periods.map((p) => {
    const kind = p.kind === 'SMOG' ? 'Smog' : 'Rain';
    const from = wallClock(run.start_time, p.start_sec);
    const place = p.radius_m === null ? '' : ' (local)';
    const end =
      p.end_sec >= run.duration_sec
        ? 'until the end'
        : `clears ${wallClock(run.start_time, p.end_sec)}`;
    return `${kind}${place} from ${from}, ${end}`;
  });
  return `Weather: ${parts.join('; ')}`;
}
