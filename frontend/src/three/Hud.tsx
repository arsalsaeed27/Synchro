/** Overlays on the 3D view, fed by the same store and panels as the rest of the page. */
import type { Geometry } from '@/api/types';
import { incidentLabel } from '@/lib/format';
import type { CurrentIncident } from '@/live/incidents';
import { preemptedJunctions } from '@/live/preemption';
import { useLive } from '@/live/store';
import { useSampled } from '@/live/useSampled';
import { KpiPanel } from '@/pages/live/panels';

type State = ReturnType<typeof useLive.getState>;
const latestDecision = (s: State) => s.decisions[0];
const heldNow = (s: State) => preemptedJunctions(s.decisions, s.t).join(' ');
const ambulanceNow = (s: State) =>
  s.current?.snapshot.vehicles.some((v) => v.type === 'ambulance') ?? false;

export function Hud({
  geometry,
  incidents,
}: {
  geometry: Geometry;
  incidents: readonly CurrentIncident[];
}) {
  const decision = useSampled(latestDecision, 600);
  const held = useSampled(heldNow, 400);
  const ambulance = useSampled(ambulanceNow, 400);
  const names = geometry.tls.filter((t) => held.split(' ').includes(t.id)).map((t) => t.name);

  return (
    <div className="pointer-events-none absolute inset-0 flex flex-col justify-between p-2 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="max-w-xl opacity-90">
          <KpiPanel />
        </div>
        {incidents.length > 0 && (
          <ul
            aria-label="Incidents in view"
            className="rounded-lg border border-border bg-bg/85 p-2"
          >
            {incidents.map((i) => (
              <li key={i.id}>
                {incidentLabel(i.type)} on {i.edge}
                <span className="text-muted"> · {i.state}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="flex flex-col items-start gap-2">
        {ambulance && names.length > 0 && (
          <p
            role="status"
            className="rounded-lg border border-bad bg-bg/90 px-3 py-2 text-bad-light"
          >
            Signals pre-empted for the ambulance: {names.join(', ')}
          </p>
        )}
        {decision && (
          <p className="max-w-lg rounded-lg border border-border bg-bg/85 px-3 py-2">
            <strong>{decision.junction}</strong> · {decision.action}
            <span className="block text-muted">{decision.reason}</span>
          </p>
        )}
      </div>
    </div>
  );
}
