/** One short line when a demand surge starts; it hides itself after a few seconds. */
import { useEffect, useRef, useState } from 'react';

import type { CurrentIncident } from '@/live/incidents';

const SHOWN_MS = 5000;

export function SurgeNotice({
  incidents,
  names,
}: {
  incidents: readonly CurrentIncident[];
  names: ReadonlyMap<string, string>;
}) {
  const announced = useRef(new Set<number>());
  const [text, setText] = useState('');
  const fresh = incidents.find((i) => i.type === 'DEMAND_SURGE' && !announced.current.has(i.id));

  useEffect(() => {
    if (!fresh) return;
    announced.current.add(fresh.id);
    setText(`Demand surge on ${names.get(fresh.edge) ?? fresh.edge}`);
  }, [fresh, names]);

  useEffect(() => {
    if (!text) return;
    const timer = window.setTimeout(() => {
      setText('');
    }, SHOWN_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [text]);

  if (!text) return null;
  return (
    <p
      role="status"
      className="pointer-events-none absolute left-1/2 top-2 z-10 -translate-x-1/2 rounded bg-header/90 px-3 py-1 text-sm"
    >
      {text}
    </p>
  );
}
