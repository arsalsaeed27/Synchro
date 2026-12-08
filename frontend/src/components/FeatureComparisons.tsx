/**
 * One section per feature. F2 and F3 are measured offline (python -m synchro.runtime.feature_analysis)
 * and only read here; F4 shows the incidents of the runs being compared plus the offline
 * one-incident-at-a-time results.
 */
import type { Run } from '@/api/types';
import { IncidentImpacts } from '@/components/IncidentImpacts';
import { Panel } from '@/components/common';
import f2 from '@/data/f2-scenarios.json';
import f3 from '@/data/f3-coordination.json';
import f4 from '@/data/f4-incidents.json';
import { percentChange, signedPercent } from '@/lib/impact';
import { MODE_LABEL, incidentLabel, number } from '@/lib/format';

interface Metrics {
  readonly avg_waiting_time_sec: number;
  readonly avg_queue_length: number;
  readonly avg_travel_time_sec: number;
}

const KEYS = ['avg_waiting_time_sec', 'avg_queue_length', 'avg_travel_time_sec'] as const;

function Table({
  head,
  rows,
}: {
  head: readonly string[];
  rows: readonly { label: string; first: Metrics; second: Metrics }[];
}) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <td>{row.label}</td>
              {KEYS.map((key) => (
                <td key={key}>
                  {number(row.first[key])} → {number(row.second[key])} (
                  {signedPercent(percentChange(row.second[key], row.first[key]))})
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const METRIC_HEAD = ['Wait (s)', 'Queue (veh)', 'Travel (s)'];

export function FeatureComparisons({ runs }: { runs: readonly Run[] }) {
  return (
    <div className="mt-4 flex flex-col gap-4">
      <Panel title="F2 · Traffic scenarios">
        <p className="mb-2 text-sm text-muted">
          Fixed timer → adaptive for the four demand presets on {f2.network}. Measured offline: seed{' '}
          {f2.seed}, {f2.duration_sec} s, no incidents.
        </p>
        <Table
          head={['Scenario', ...METRIC_HEAD]}
          rows={f2.rows.map((r) => ({ label: r.scenario, first: r.fixed, second: r.adaptive }))}
        />
      </Panel>
      <Panel title="F3 · Coordination between signals">
        <p className="mb-2 text-sm text-muted">
          Adaptive without → with coordination; a negative change means coordination helps. Measured
          offline: seed {f3.seed}, {f3.duration_sec} s. In the app coordination is locked to the
          control mode.
        </p>
        <Table
          head={['Network · scenario', ...METRIC_HEAD]}
          rows={f3.rows.map((r) => ({
            label: `${r.network} · ${r.scenario}`,
            first: r.off,
            second: r.on,
          }))}
        />
      </Panel>
      <Panel title="F4 · Incidents">
        <p className="mb-2 text-sm text-muted">Traffic before, during and after each incident.</p>
        {runs.map((run) => (
          <section key={run.id} className="mb-4">
            <h3 className="mb-1 font-medium">
              {MODE_LABEL[run.control_mode]} (run {run.id})
            </h3>
            <IncidentImpacts runId={run.id} />
          </section>
        ))}
        <h3 className="mb-1 font-medium">One incident at a time (offline, seed {f4.seed})</h3>
        <p className="mb-2 text-sm text-muted">
          Rush hour builds up by itself: compare each incident with the no-incident control.
        </p>
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Incident</th>
                <th>Control</th>
                <th>Wait pre / during / post (s)</th>
                <th>Change during, post</th>
              </tr>
            </thead>
            <tbody>
              {f4.rows.map((r) => (
                <tr key={`${r.type}-${r.mode}`}>
                  <td>
                    {r.type === 'NO_INCIDENT' ? 'No incident (control)' : incidentLabel(r.type)}
                  </td>
                  <td>{r.mode === 'ADAPTIVE' ? MODE_LABEL.ADAPTIVE : MODE_LABEL.FIXED_TIMER}</td>
                  <td>
                    {[r.before, r.during, r.after]
                      .map((w): number | null => w.waiting_sec) // the file may hold null
                      .map((wait) => (wait === null ? '–' : number(wait)))
                      .join(' / ')}
                  </td>
                  <td>
                    {signedPercent(percentChange(r.during.waiting_sec, r.before.waiting_sec))},{' '}
                    {signedPercent(percentChange(r.after.waiting_sec, r.before.waiting_sec))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
