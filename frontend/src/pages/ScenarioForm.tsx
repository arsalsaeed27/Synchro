/** Create or edit a scenario. Pure form: data in, a validated request body out. */
import { useState, type FormEvent } from 'react';

import { useGeometry } from '@/api/hooks';
import type { DemandType, Network, ScenarioCreate } from '@/api/types';
import { Panel } from '@/components/common';
import { Field } from '@/components/Field';
import { IncidentFields } from '@/components/IncidentFields';
import { NetworkSummary } from '@/components/NetworkSummary';
import { VehicleMix } from '@/components/VehicleMix';
import { DEMAND_LABEL } from '@/lib/format';
import { checkScenario, mixIsValid, type ScenarioDraft } from '@/lib/scenarioForm';
import { LIMITS, newIncident, type IncidentDraft } from '@/lib/validation';
import { CUSTOM, PRESETS } from '@/lib/scenarioPresets';
import { roads as roadsOf } from '@/map/geometry';

const DEMANDS = Object.keys(DEMAND_LABEL) as DemandType[];

interface Props {
  readonly initial: ScenarioDraft;
  readonly networks: readonly Network[];
  readonly busy: boolean;
  readonly onSubmit: (body: ScenarioCreate, thenRun: boolean) => void;
}

const WEATHER = [
  ['CLEAR', 'Clear'],
  ['RAIN', 'Rain'],
  ['SMOG', 'Smog'],
  ['RAIN_THEN_CLEAR', 'Rain then clears'],
  ['RANDOM', 'Random'],
] as const;

export function ScenarioForm({ initial, networks, busy, onSubmit }: Props) {
  const [draft, setDraft] = useState(initial);
  const [submitted, setSubmitted] = useState(false);
  const geometry = useGeometry(draft.networkId ?? undefined);
  const roads = geometry.data ? roadsOf(geometry.data) : [];
  const preset = PRESETS.find(
    (p) =>
      p.startTime === draft.startTime &&
      String(p.durationSec) === draft.duration &&
      p.demand === draft.demand,
  );

  const check = checkScenario(draft, roads);
  const errors = submitted ? check.errors : {};
  const set = (change: Partial<ScenarioDraft>) => {
    setDraft((d) => ({ ...d, ...change }));
  };
  const setIncident = (next: IncidentDraft) => {
    set({ incidents: draft.incidents.map((i) => (i.key === next.key ? next : i)) });
  };

  const submit = (event: FormEvent, thenRun: boolean) => {
    event.preventDefault();
    setSubmitted(true);
    if (check.value) onSubmit(check.value, thenRun);
  };

  return (
    <form
      noValidate
      className="grid gap-4 lg:grid-cols-2"
      onSubmit={(e) => {
        submit(e, false);
      }}
    >
      <Panel title="Network" className="lg:col-span-2">
        <div role="radiogroup" aria-label="Network" className="grid gap-3 md:grid-cols-3">
          {networks.map((network) => (
            <label
              key={network.id}
              className={`flex cursor-pointer gap-2 rounded-lg border p-3 ${
                draft.networkId === network.id ? 'border-accent' : 'border-border'
              } ${network.simulatable ? '' : 'opacity-60'}`}
            >
              <input
                type="radio"
                name="network"
                aria-label={network.name}
                disabled={!network.simulatable}
                checked={draft.networkId === network.id}
                onChange={() => {
                  // road names belong to a network: drop incidents' targets
                  set({
                    networkId: network.id,
                    incidents: draft.incidents.map((i) => ({ ...i, edge: '', lane: '' })),
                  });
                }}
              />
              <NetworkSummary network={network} />
            </label>
          ))}
        </div>
        {errors.networkId && <p className="mt-2 text-xs text-bad-light">{errors.networkId}</p>}
      </Panel>

      <Panel title="Basics">
        <div className="flex flex-col gap-3">
          <Field label="Name" error={errors.name}>
            {(control) => (
              <input
                {...control}
                className="input"
                value={draft.name}
                onChange={(e) => {
                  set({ name: e.target.value });
                }}
              />
            )}
          </Field>
          <Field label="Demand">
            {(control) => (
              <select
                {...control}
                className="input"
                value={draft.demand}
                onChange={(e) => {
                  set({ demand: DEMANDS.find((d) => d === e.target.value) ?? 'ROUTINE' });
                }}
              >
                {DEMANDS.map((demand) => (
                  <option key={demand} value={demand}>
                    {DEMAND_LABEL[demand]}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field
            label="Duration (s)"
            error={errors.duration}
            hint={`${LIMITS.scenarioSec[0]} to ${LIMITS.scenarioSec[1]} simulated seconds`}
          >
            {(control) => (
              <input
                {...control}
                className="input"
                inputMode="numeric"
                value={draft.duration}
                onChange={(e) => {
                  set({ duration: e.target.value });
                }}
              />
            )}
          </Field>
          <Field label="Random seed" error={errors.seed} hint="Same seed, same traffic">
            {(control) => (
              <input
                {...control}
                className="input"
                inputMode="numeric"
                value={draft.seed}
                onChange={(e) => {
                  set({ seed: e.target.value });
                }}
              />
            )}
          </Field>
          <Field label="Preset" hint={preset?.note ?? 'Fills in start time, length and demand.'}>
            {(control) => (
              <select
                {...control}
                className="input"
                value={preset?.id ?? CUSTOM}
                onChange={(e) => {
                  const chosen = PRESETS.find((p) => p.id === e.target.value);
                  if (chosen) {
                    // timing and demand only: incidents, weather and the mix stay as they are
                    set({
                      startTime: chosen.startTime,
                      duration: String(chosen.durationSec),
                      demand: chosen.demand,
                    });
                  }
                }}
              >
                {PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
                <option value={CUSTOM}>Custom</option>
              </select>
            )}
          </Field>
          <Field label="Start time" hint="24-hour clock. Demand follows the hour.">
            {(control) => (
              <input
                {...control}
                className="input"
                type="time"
                value={draft.startTime}
                onChange={(e) => {
                  set({ startTime: e.target.value });
                }}
              />
            )}
          </Field>
          <Field label="Weather" hint="Smog only forms 05:00–09:00 and 21:00–23:00.">
            {(control) => (
              <select
                {...control}
                className="input"
                value={draft.weather}
                onChange={(e) => {
                  set({ weather: WEATHER.find(([v]) => v === e.target.value)?.[0] ?? 'CLEAR' });
                }}
              >
                {WEATHER.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <label className="flex min-h-touch items-center gap-2">
            <input type="checkbox" checked readOnly disabled />
            Coordinate neighbouring signals (always on for adaptive runs)
          </label>
        </div>
      </Panel>

      <Panel title="Traffic">
        <VehicleMix
          mix={draft.mix}
          onChange={(mix) => {
            set({ mix });
          }}
        />
      </Panel>

      <Panel title="Scheduled incidents" className="lg:col-span-2">
        {draft.networkId === null && <p className="text-muted">Choose a network first.</p>}
        <div className="flex flex-col gap-4">
          {draft.incidents.map((incident, index) => (
            <fieldset key={incident.key} className="rounded-lg border border-border p-3">
              <legend className="px-1 text-sm font-medium">Incident {index + 1}</legend>
              <IncidentFields
                draft={incident}
                roads={roads}
                geometry={geometry.data}
                scheduled
                errors={Object.fromEntries(
                  ['edge', 'lane', 'severity', 'start', 'duration'].flatMap((field) => {
                    const message = errors[`incidents.${index}.${field}`];
                    return message ? [[field, message]] : [];
                  }),
                )}
                onChange={setIncident}
              />
              <button
                type="button"
                className="btn-danger mt-3"
                onClick={() => {
                  set({ incidents: draft.incidents.filter((i) => i.key !== incident.key) });
                }}
              >
                Remove incident {index + 1}
              </button>
            </fieldset>
          ))}
        </div>
        {errors.incidents && <p className="text-xs text-bad-light">{errors.incidents}</p>}
        <button
          type="button"
          className="btn-secondary mt-3"
          disabled={draft.networkId === null || draft.incidents.length >= LIMITS.maxIncidents}
          onClick={() => {
            set({ incidents: [...draft.incidents, newIncident()] });
          }}
        >
          Add incident
        </button>
      </Panel>

      <div className="flex flex-wrap items-center gap-3 lg:col-span-2">
        {/* a wrong mix blocks submitting at once; other errors appear on the first attempt */}
        <button type="submit" className="btn-primary" disabled={busy || !mixIsValid(draft.mix)}>
          Save scenario
        </button>
        <button
          type="button"
          className="btn-secondary"
          disabled={busy || !mixIsValid(draft.mix)}
          onClick={(e) => {
            submit(e, true);
          }}
        >
          Save and start a run
        </button>
        {submitted && !check.value && (
          <p role="alert" className="text-sm text-bad-light">
            Please correct the marked fields.
          </p>
        )}
      </div>
    </form>
  );
}
