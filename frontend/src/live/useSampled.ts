/**
 * Read the live store a few times a second instead of on every message: at max speed the stream
 * delivers hundreds of messages a second and the side panels need not re-render that often.
 */
import { useEffect, useState } from 'react';

import { useLive } from './store';

type State = ReturnType<typeof useLive.getState>;

// SC: generics — T is whatever the selector returns.
export function useSampled<T>(select: (state: State) => T, intervalMs = 250): T {
  const [value, setValue] = useState(() => select(useLive.getState()));
  useEffect(() => {
    const timer = setInterval(() => {
      setValue(() => select(useLive.getState()));
    }, intervalMs);
    return () => {
      clearInterval(timer);
    };
  }, [select, intervalMs]);
  return value;
}
