/** Start a run: network, scenario, mode, seed and speed (coordination follows the mode). */
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { ConflictError, RateLimitedError, errorMessage } from '@/api/errors';
import { useNetworks, useRunOptions, useScenarios } from '@/api/hooks';
import { useCreateScenario, useStartRun } from '@/api/mutations';
import type { ControlMode, Network, RunSpeed, Scenario } from '@/api/types';
import { PageHeader, Panel } from '@/components/common';
import { Field } from '@/components/Field';
import { NetworkSummary } from '@/components/NetworkSummary';
import { Empty, QueryState } from '@/components/states';
import { DEMAND_LABEL, MODE_LABEL } from '@/lib/format';
import { scenarioCopy } from '@/lib/scenarioCopy';
import { LIMITS, toInteger } from '@/lib/validation';

import { SPEEDS } from './speeds';

const MODES: readonly ControlMode[] = ['ADAPTIVE', 'FIXED_TIMER'];

export function LaunchPage() {
  const networks = useNetworks();
  const scenarios = useScenarios();
  return (
    <>
      <PageHeader title="Start a run" />
      <QueryState query={networks}>
        {(networkPage) => (
          <QueryState query={scenarios}>
            {(scenarioPage) =>
              scenarioPage.total === 0 ? (
                <Empty>
                  No scenarios yet.{' '}
                  <Link className="link" to="/scenarios/new">
                    Create one
                  </Link>
                  .
                </Empty>
              ) : (
                <Launcher networks={networkPage.items} scenarios={scenarioPage.items} />
              )
            }
          </QueryState>
        )}
      </QueryState>
    </>
  );
}

function Launcher({
  networks,
  scenarios,
}: {
  networks: readonly Network[];
  scenarios: readonly Scenario[];
}) {
  const [params] = useSearchParams();
  const asked = scenarios.find((s) => s.id === Number(params.get('scenario')));
  const first = asked ?? scenarios[0];
  const [networkId, setNetworkId] = useState(first?.network_id ?? 0);
  const [scenarioId, setScenarioId] = useState(first?.id ?? 0);
  const [mode, setMode] = useState<ControlMode>('ADAPTIVE');
  const [speed, setSpeed] = useState<RunSpeed>('3x');
  const [autoIncidents, setAutoIncidents] = useState(true);
  const [raining, setRaining] = useState(false);
  // null means "as the scenario has it"
  const [seedText, setSeedText] = useState<string | null>(null);

  const options = useRunOptions();
  const create = useCreateScenario();
  const start = useStartRun();
  const navigate = useNavigate();

  const network = networks.find((n) => n.id === networkId);
  const available = scenarios.filter((s) => s.network_id === networkId);
  const scenario = available.find((s) => s.id === scenarioId) ?? available[0];
  const seedValue = seedText ?? String(scenario?.random_seed ?? '');
  const seed = toInteger(seedValue);
  const seedOk = seed !== null && seed <= LIMITS.seed[1];
  // locked to the mode: the user sees it but cannot change it
  const coordination = mode === 'ADAPTIVE';
  const changed = scenario !== undefined && seed !== scenario.random_seed;
  const busy = create.isPending || start.isPending;
  const failure = start.error ?? create.error;

  const choose = (id: number) => {
    setScenarioId(id);
    setSeedText(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!scenario || !seedOk) return;
    create.reset();
    start.reset();
    try {
      let id = scenario.id;
      if (changed) {
        id = (await create.mutateAsync(scenarioCopy(scenario, seed))).id;
        choose(id); // a retry (e.g. after "too many runs") starts the copy, not a second one
      }
      const run = await start.mutateAsync({
        scenario_id: id,
        mode,
        speed,
        coordination_enabled: coordination,
        auto_incidents: autoIncidents,
        weather: raining ? 'RAIN' : 'CLEAR',
      });
      navigate(`/runs/${run.run_id}`);
    } catch {
      // shown below from create.error / start.error
    }
  };

  return (
    <form className="grid gap-4 lg:grid-cols-2" onSubmit={(e) => void submit(e)}>
      <Panel title="Where">
        <div className="flex flex-col gap-3">
          <Field label="Network">
            {(control) => (
              <select
                {...control}
                className="input"
                value={networkId}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setNetworkId(next);
                  choose(scenarios.find((s) => s.network_id === next)?.id ?? 0);
                }}
              >
                {networks
                  .filter((n) => n.simulatable)
                  .map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.name}
                    </option>
                  ))}
              </select>
            )}
          </Field>
          {network && <NetworkSummary network={network} />}
          <Field label="Scenario">
            {(control) => (
              <select
                {...control}
                className="input"
                value={scenario?.id ?? ''}
                onChange={(e) => {
                  choose(Number(e.target.value));
                }}
              >
                {available.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {scenario && (
            <p className="text-sm text-muted">
              {DEMAND_LABEL[scenario.demand_type]}, {scenario.duration_sec} s,{' '}
              {scenario.incidents.length} scheduled incident(s)
            </p>
          )}
          {!scenario && <p className="text-muted">This network has no scenarios yet.</p>}
        </div>
      </Panel>
      <Panel title="How">
        <div className="flex flex-col gap-3">
          <fieldset className="flex gap-4">
            <legend className="mb-1 text-sm font-medium">Control mode</legend>
            {MODES.map((m) => (
              <label key={m} className="flex min-h-touch items-center gap-2">
                <input
                  type="radio"
                  name="mode"
                  checked={mode === m}
                  onChange={() => {
                    setMode(m);
                  }}
                />
                {MODE_LABEL[m]}
              </label>
            ))}
          </fieldset>
          <div>
            <label className="flex min-h-touch items-center gap-2">
              <input type="checkbox" checked={coordination} readOnly disabled />
              Coordination between signals
            </label>
            <p className="text-sm text-muted">
              Set by the control mode: always on for adaptive, always off for fixed-timer.
            </p>
          </div>
          <div>
            <label className="flex min-h-touch items-center gap-2">
              <input
                type="checkbox"
                checked={autoIncidents}
                onChange={(e) => {
                  setAutoIncidents(e.target.checked);
                }}
              />
              Automatic incidents
            </label>
            <p className="text-sm text-muted">
              Breakdowns, accidents, blockages, surges and ambulances, fixed by the seed
              {options.data ? `: about ${options.data.incidents_per_hour} per simulated hour` : ''}.
            </p>
          </div>
          <Field label="Weather">
            {(control) => (
              <select
                {...control}
                className="input"
                value={raining ? 'RAIN' : 'CLEAR'}
                onChange={(e) => {
                  setRaining(e.target.value === 'RAIN');
                }}
              >
                <option value="CLEAR">As the scenario says</option>
                <option value="RAIN">Rain for the whole run</option>
              </select>
            )}
          </Field>
          <Field label="Seed" error={seedOk ? undefined : 'A whole number from 0.'}>
            {(control) => (
              <input
                {...control}
                className="input"
                inputMode="numeric"
                value={seedValue}
                onChange={(e) => {
                  setSeedText(e.target.value);
                }}
              />
            )}
          </Field>
          <Field label="Speed">
            {(control) => (
              <select
                {...control}
                className="input"
                value={speed}
                onChange={(e) => {
                  setSpeed(SPEEDS.find((s) => s === e.target.value) ?? '3x');
                }}
              >
                {SPEEDS.map((s) => (
                  <option key={s} value={s}>
                    {s === 'max' ? 'As fast as possible' : `${s} real time`}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {changed && (
            <p className="text-sm text-info">
              The seed is part of a scenario: a copy with your value will be saved and run.
            </p>
          )}
        </div>
      </Panel>
      <div className="flex flex-col gap-3 lg:col-span-2">
        {failure && (
          <div role="alert" className="rounded-lg border border-bad p-3">
            <p className="font-medium text-bad-light">
              {failure instanceof RateLimitedError
                ? 'Too many runs at once'
                : failure instanceof ConflictError
                  ? 'Not possible right now'
                  : 'The run did not start'}
            </p>
            <p className="text-sm">{errorMessage(failure)}</p>
            {failure instanceof RateLimitedError && (
              <Link className="link text-sm" to="/runs">
                See the running runs and stop one
              </Link>
            )}
          </div>
        )}
        <button
          type="submit"
          className="btn-primary self-start"
          disabled={busy || !scenario || !seedOk}
        >
          {busy ? 'Starting…' : 'Start run'}
        </button>
      </div>
    </form>
  );
}
