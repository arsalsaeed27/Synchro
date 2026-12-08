/** Pause, speed, stop and live incident injection (operators only). */
import { useState, type FormEvent } from 'react';

import { errorMessage } from '@/api/errors';
import { useClearIncident, useControlRun, useInjectIncident, useStopRun } from '@/api/mutations';
import type { Geometry, RunSpeed } from '@/api/types';
import { Panel } from '@/components/common';
import { IncidentFields } from '@/components/IncidentFields';
import { Empty } from '@/components/states';
import { toast } from '@/components/toasts';
import { INCIDENT_LABEL, incidentLabel } from '@/lib/format';
import { checkIncident, newIncident, type Errors } from '@/lib/validation';
import type { CurrentIncident } from '@/live/incidents';
import { roads as roadsOf } from '@/map/geometry';

import { SPEEDS } from '../speeds';

export function RunControls({
  runId,
  paused,
  speed,
}: {
  runId: number;
  paused: boolean;
  speed: string;
}) {
  const control = useControlRun(runId);
  const stop = useStopRun(runId);
  const [confirming, setConfirming] = useState(false);

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        className="btn-secondary"
        disabled={control.isPending}
        onClick={() => {
          control.mutate({ paused: !paused });
        }}
      >
        {paused ? 'Resume' : 'Pause'}
      </button>
      <label className="flex items-center gap-2 text-sm text-muted">
        Speed
        <select
          className="input w-auto"
          value={speed}
          onChange={(e) => {
            const next: RunSpeed | undefined = SPEEDS.find((s) => s === e.target.value);
            if (next) control.mutate({ speed: next });
          }}
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="btn-danger"
        disabled={stop.isPending}
        onClick={() => {
          if (!confirming) {
            setConfirming(true);
            return;
          }
          setConfirming(false);
          stop.mutate(undefined);
        }}
        onBlur={() => {
          setConfirming(false);
        }}
      >
        {confirming ? 'Confirm stop' : 'Stop run'}
      </button>
    </div>
  );
}

export function InjectPanel({ runId, geometry }: { runId: number; geometry: Geometry }) {
  const [draft, setDraft] = useState(() => ({ ...newIncident(), duration: '120' }));
  const [errors, setErrors] = useState<Errors>({});
  const inject = useInjectIncident(runId);
  const roads = roadsOf(geometry);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const check = checkIncident(draft, null, roads);
    setErrors(check.errors);
    if (!check.value) return;
    inject.mutate(check.value, {
      onSuccess: () => {
        toast.success(`${INCIDENT_LABEL[draft.type]} sent to the simulation.`);
      },
    });
  };

  return (
    <Panel title="Inject an incident">
      <form noValidate onSubmit={submit} className="flex flex-col gap-3">
        <IncidentFields
          draft={draft}
          roads={roads}
          geometry={geometry}
          errors={errors}
          scheduled={false}
          onChange={setDraft}
        />
        {inject.error && (
          <p role="alert" className="text-sm text-bad-light">
            {errorMessage(inject.error)}
          </p>
        )}
        <button type="submit" className="btn-primary self-start" disabled={inject.isPending}>
          Inject
        </button>
      </form>
    </Panel>
  );
}

/** Accidents between driving vehicles clear themselves: there is nothing to clear by hand. */
const LIVE_ACCIDENT_IDS = 900_000;

export function IncidentList({
  runId,
  incidents,
  canClear,
  canLocate,
  selected,
  onLocate,
}: {
  runId: number;
  incidents: readonly CurrentIncident[];
  canClear: boolean;
  /** False when there is nowhere to go yet (not applied, unknown road, no ambulance). */
  canLocate: (incident: CurrentIncident) => boolean;
  selected: number | null;
  onLocate: (id: number) => void;
}) {
  const clear = useClearIncident(runId);
  return (
    <Panel title="Incidents">
      {incidents.length === 0 ? (
        <Empty>No active incident</Empty>
      ) : (
        <ul className="flex flex-col gap-2 text-sm">
          {incidents.map((incident) => {
            const name = `${incidentLabel(incident.type)} on ${incident.edge}`;
            const locatable = canLocate(incident);
            return (
              <li
                key={incident.id}
                className={`flex flex-wrap items-center gap-2 rounded border p-1 ${
                  selected === incident.id ? 'border-accent' : 'border-transparent'
                }`}
              >
                <button
                  type="button"
                  className="min-h-touch flex-1 text-left disabled:cursor-default"
                  disabled={!locatable}
                  aria-current={selected === incident.id}
                  onClick={() => {
                    onLocate(incident.id);
                  }}
                >
                  {name}
                  <span className="text-muted"> · {incident.state}</span>
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label={`Locate ${name}`}
                  disabled={!locatable}
                  onClick={() => {
                    onLocate(incident.id);
                  }}
                >
                  Locate
                </button>
                {canClear && incident.id < LIVE_ACCIDENT_IDS && (
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={clear.isPending}
                    onClick={() => {
                      clear.mutate(incident.id);
                    }}
                  >
                    Clear
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
