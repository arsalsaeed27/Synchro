/** The simulated time, bottom left of the 3D view: a small pill with a sun or a moon. */
import { startMinutes, wallClock } from '@/lib/clock';
import { useLive } from '@/live/store';
import { useSampled } from '@/live/useSampled';

import { daylight } from './scene/daylight';

const seconds = (s: ReturnType<typeof useLive.getState>) => Math.floor(s.t);

export function ClockPill({ startTime }: { startTime: string }) {
  const now = useSampled(seconds, 500);
  const day = daylight(startMinutes(startTime) + now / 60) > 0.5;
  return (
    <div
      role="timer"
      aria-label="Simulated time"
      className="pointer-events-none absolute bottom-2 left-2 z-10 flex items-center gap-2 rounded-full bg-black/45 px-3 py-1 text-base font-medium text-white"
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        {day ? (
          <g stroke="#ffd23f" strokeWidth="2" strokeLinecap="round">
            <circle cx="12" cy="12" r="4" fill="#ffd23f" />
            <path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" />
          </g>
        ) : (
          <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="#cfd8ff" />
        )}
      </svg>
      <span>{wallClock(startTime, now)}</span>
    </div>
  );
}
