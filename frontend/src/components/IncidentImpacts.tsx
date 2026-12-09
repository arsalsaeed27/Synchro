/** Each incident of one run: traffic before, during and after it, with the percentage change. */
import { useIncidents } from '@/api/hooks';
import { isWeather } from '@/live/incidents';
import type { Incident } from '@/api/types';
import { Empty, QueryState } from '@/components/states';
import { signedPercent, percentChange } from '@/lib/impact';
import { INCIDENT_LABEL, clock, number } from '@/lib/format';

const COLUMNS = [
  { key: 'waiting_sec', label: 'Wait (s)' },
  { key: 'queue_veh', label: 'Queue (veh)' },
  { key: 'travel_sec', label: 'Travel (s)' },
] as const;

const value = (v: number | null): string => (v === null ? '–' : number(v));

/** Whether another incident ran at the same time: then the figures mix their effects. */
const overlaps = (i: Incident, rows: readonly Incident[]): boolean =>
  rows.some(
    (o) =>
      o.id !== i.id &&
      o.applied_at !== null &&
      i.applied_at !== null &&
      o.applied_at < (i.cleared_at ?? Infinity) &&
      i.applied_at < (o.cleared_at ?? Infinity),
  );

function status(i: Incident): string {
  if (i.rejected_reason) return `rejected (${i.rejected_reason})`;
  if (i.applied_at === null) return '';
  const end = i.cleared_at === null ? '' : ` to ${clock(i.cleared_at)}`;
  return `from ${clock(i.applied_at)}${end}`;
}

export function IncidentImpacts({ runId }: { runId: number }) {
  const incidents = useIncidents(runId);
  return (
    <QueryState query={incidents}>
      {(all) => {
        // pending incidents (not yet applied, not refused) are never listed
        const rows = all.filter(
          (i) => !isWeather(i.type) && (i.applied_at !== null || i.rejected_reason !== null),
        );
        return rows.length === 0 ? (
          <Empty>This run had no incidents.</Empty>
        ) : (
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-muted">
                <tr>
                  <th>Incident</th>
                  <th>When</th>
                  {COLUMNS.map((c) => (
                    <th key={c.key}>{c.label}: pre / during / post (change)</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[...rows]
                  .sort((a, b) => a.start_at_sec - b.start_at_sec)
                  .map((i) => {
                    const m = i.impact;
                    return (
                      <tr key={i.id} className="border-b border-border">
                        <td className="py-1">
                          {INCIDENT_LABEL[i.type]}
                          {i.automatic ? ' (automatic)' : ''}
                          {overlaps(i, rows) ? ' · overlapped' : ''}
                        </td>
                        <td className="text-muted">{status(i)}</td>
                        {COLUMNS.map(({ key }) => (
                          <td key={key}>
                            {m
                              ? `${value(m.before[key])} / ${value(m.during[key])} / ${value(m.after[key])} (${signedPercent(percentChange(m.during[key], m.before[key]))}, ${signedPercent(percentChange(m.after[key], m.before[key]))})`
                              : '–'}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
              </tbody>
            </table>
            <p className="mt-2 text-sm text-muted">
              Pre and post are the 5 minutes before the start and after the end. Changes are during
              and post against pre. &quot;Overlapped&quot; rows share their time with another
              incident, so their figures mix both.
            </p>
          </div>
        );
      }}
    </QueryState>
  );
}
