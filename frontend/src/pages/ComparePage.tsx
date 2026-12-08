/** Two completed runs of the same scenario side by side. */
import { useSearchParams } from 'react-router-dom';

import { useRuns } from '@/api/hooks';
import type { Run } from '@/api/types';
import { GroupedBars } from '@/components/charts';
import { FeatureComparisons } from '@/components/FeatureComparisons';
import { PageHeader, Panel } from '@/components/common';
import { Field } from '@/components/Field';
import { Empty, QueryState } from '@/components/states';
import { comparable, compareSummaries, formatChange, type Verdict } from '@/lib/compare';
import { MODE_LABEL, number } from '@/lib/format';

const runLabel = (run: Run): string =>
  `Run ${run.id} · ${MODE_LABEL[run.control_mode]} · ${run.scenario_name} (${run.network_name})`;

export function ComparePage() {
  const runs = useRuns({ limit: 500, offset: 0, status: 'COMPLETED' });
  return (
    <>
      <PageHeader title="Compare runs" />
      <QueryState query={runs}>{(page) => <Picker runs={page.items} />}</QueryState>
    </>
  );
}

function Picker({ runs }: { runs: readonly Run[] }) {
  const [params, setParams] = useSearchParams();
  const chosenA = runs.find((r) => r.id === Number(params.get('a')));
  const partners = chosenA ? runs.filter((r) => comparable(chosenA, r)) : [];
  // default partner: the newest run of the other control mode
  const chosenB =
    partners.find((r) => r.id === Number(params.get('b'))) ??
    partners.find((r) => r.control_mode !== chosenA?.control_mode);

  // the fixed-timer run is the baseline, whichever was picked first
  const swap = chosenA?.control_mode === 'ADAPTIVE' && chosenB?.control_mode === 'FIXED_TIMER';
  const base = swap ? chosenB : chosenA;
  const other = swap ? chosenA : chosenB;

  if (runs.length < 2) {
    return (
      <>
        <Empty>Two completed runs of one scenario are needed. Finish some runs first.</Empty>
        <FeatureComparisons runs={runs} />
      </>
    );
  }
  return (
    <>
      <Panel className="mb-4">
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="First run">
            {(control) => (
              <select
                {...control}
                className="input"
                value={chosenA?.id ?? ''}
                onChange={(e) => {
                  setParams(e.target.value ? { a: e.target.value } : {});
                }}
              >
                <option value="">Choose…</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {runLabel(r)}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Second run" hint="Only completed runs of the same scenario and seed.">
            {(control) => (
              <select
                {...control}
                className="input"
                disabled={partners.length === 0}
                value={chosenB?.id ?? ''}
                onChange={(e) => {
                  setParams({ a: String(chosenA?.id), b: e.target.value });
                }}
              >
                <option value="">Choose…</option>
                {partners.map((r) => (
                  <option key={r.id} value={r.id}>
                    {runLabel(r)}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        {chosenA && partners.length === 0 && (
          <p className="mt-3 text-muted">
            No other completed run of this scenario. Start one with the other control mode.
          </p>
        )}
      </Panel>
      {base && other && <Comparison base={base} other={other} />}
      <FeatureComparisons runs={base && other ? [base, other] : []} />
    </>
  );
}

const VERDICT_CLASS: Readonly<Record<Verdict, string>> = {
  better: 'text-good-light',
  worse: 'text-bad-light',
  same: 'text-muted',
  unknown: 'text-muted',
};

function Comparison({ base, other }: { base: Run; other: Run }) {
  if (!base.summary || !other.summary) return null;
  const rows = compareSummaries(base.summary, other.summary);
  const name = (run: Run) => `${MODE_LABEL[run.control_mode]} (run ${run.id})`;
  const [first, second] = [name(base), name(other)];
  return (
    <>
      <Panel className="mb-4">
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Metric</th>
                <th>{first}</th>
                <th>{second}</th>
                <th>Change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.metric.key}>
                  <td>{row.metric.label}</td>
                  <td>{number(row.base, 2)}</td>
                  <td>{number(row.value, 2)}</td>
                  <td className={VERDICT_CLASS[row.verdict]}>
                    {formatChange(row.change)}
                    {row.verdict === 'better' || row.verdict === 'worse' ? ` · ${row.verdict}` : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-muted">
          Change is {second} compared with {first}. Lower is better except throughput and vehicles
          completed. Incidents injected into only one of the runs make this unfair.
        </p>
      </Panel>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {rows.map((row) => (
          <Panel key={row.metric.key}>
            <GroupedBars
              title={row.metric.label}
              data={[{ name: row.metric.label, base: row.base, other: row.value }]}
              series={[
                { key: 'base', label: first },
                { key: 'other', label: second },
              ]}
              height={180}
            />
          </Panel>
        ))}
      </div>
    </>
  );
}
