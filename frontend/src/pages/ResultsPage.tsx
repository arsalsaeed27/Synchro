/** What a finished (or stopped) run produced. */
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import {
  DECISION_PAGE,
  useDecisions,
  useIncidents,
  useMetrics,
  useNetwork,
  useRun,
} from '@/api/hooks';
import type { NetworkDetail, Run } from '@/api/types';
import { GroupedBars, TimeChart } from '@/components/charts';
import { PageHeader, Pager, Panel, Stat, StatusPill } from '@/components/common';
import { Empty, QueryState } from '@/components/states';
import { INCIDENT_LABEL, MODE_LABEL, clock, dateTime, number } from '@/lib/format';
import { STOPPED_MESSAGE } from '@/lib/runStatus';
import { byTime } from '@/lib/series';

export function ResultsPage() {
  const runId = Number(useParams().runId);
  const run = useRun(runId);
  return <QueryState query={run}>{(data) => <Results key={data.id} run={data} />}</QueryState>;
}

function Results({ run }: { run: Run }) {
  const network = useNetwork(run.network_id);
  const active = run.status === 'QUEUED' || run.status === 'RUNNING';
  const s = run.summary;

  return (
    <>
      <PageHeader title={`Results · run ${run.id}`}>
        {run.status === 'COMPLETED' && (
          <Link className="btn-primary" to={`/compare?a=${run.id}`}>
            Compare with another run
          </Link>
        )}
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-3 text-sm text-muted">
        <StatusPill run={run} />
        <span>{run.scenario_name}</span>
        <span>{run.network_name}</span>
        <span>{MODE_LABEL[run.control_mode]}</span>
        <span>{dateTime(run.created_at)}</span>
      </div>
      {active && (
        <p className="panel mb-3">
          This run is still going.{' '}
          <Link className="link" to={`/runs/${run.id}`}>
            Watch it live
          </Link>
        </p>
      )}
      {run.status === 'FAILED' && (
        <p className="panel mb-3">
          {run.error_message === STOPPED_MESSAGE
            ? 'You or another operator stopped this run'
            : (run.error_message ?? 'The run failed')}
          . It ended at {clock(run.sim_time_sec)}, so it has no summary.
        </p>
      )}
      {s && (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Stat label="Average wait" value={`${number(s.avg_waiting_time_sec)} s`} />
          <Stat label="Average queue" value={number(s.avg_queue_length)} />
          <Stat label="Longest queue" value={s.max_queue_length} />
          <Stat label="Average travel time" value={`${number(s.avg_travel_time_sec)} s`} />
          <Stat label="Throughput (veh/h)" value={number(s.throughput_veh, 0)} />
          <Stat label="Vehicles completed" value={s.vehicles_completed} />
        </div>
      )}
      <div className="flex flex-col gap-4">
        <QueryState query={network}>
          {(data) => <Charts runId={run.id} network={data} />}
        </QueryState>
        <Incidents runId={run.id} />
        <QueryState query={network}>
          {(data) => <DecisionLog runId={run.id} network={data} />}
        </QueryState>
      </div>
    </>
  );
}

function Charts({ runId, network }: { runId: number; network: NetworkDetail }) {
  const metrics = useMetrics(runId);
  const series = network.junctions.map((j) => ({ key: String(j.id), label: j.name }));
  return (
    <QueryState query={metrics}>
      {(rows) => {
        if (rows.length === 0) return <Empty>No metric samples were recorded.</Empty>;
        const perJunction = network.junctions.map((junction) => {
          const mine = rows.filter((r) => r.junction_id === junction.id);
          const mean = mine.reduce((sum, r) => sum + r.queue_length, 0) / Math.max(1, mine.length);
          return { name: junction.name, queue: Math.round(mean * 10) / 10 };
        });
        return (
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel>
              <TimeChart
                title="Queue length over time"
                data={byTime(rows, (r) => r.queue_length)}
                series={series}
              />
            </Panel>
            <Panel>
              <TimeChart
                title="Average wait at the junction (s)"
                data={byTime(rows, (r) => r.avg_waiting_time_sec)}
                series={series}
              />
            </Panel>
            <Panel className="xl:col-span-2">
              <GroupedBars
                title="Average queue per junction"
                data={perJunction}
                series={[{ key: 'queue', label: 'Vehicles queued' }]}
              />
            </Panel>
          </div>
        );
      }}
    </QueryState>
  );
}

const value = (v: number | null | undefined): string => (v == null ? '–' : number(v));

/** The run's incidents (scheduled and automatic) with what each did to traffic. */
function Incidents({ runId }: { runId: number }) {
  const incidents = useIncidents(runId);
  return (
    <Panel title="Incidents">
      <QueryState query={incidents}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty>This run had no incidents.</Empty>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-muted">
                  <tr>
                    <th>Incident</th>
                    <th>When</th>
                    <th>Wait before / during / after (s)</th>
                    <th>Queue before / during / after</th>
                    <th>Travel before / during / after (s)</th>
                    <th>Added wait (s)</th>
                  </tr>
                </thead>
                <tbody>
                  {[...rows]
                    .sort((a, b) => a.start_at_sec - b.start_at_sec)
                    .map((i) => {
                      const m = i.impact;
                      // another incident ran at the same time: the figures mix their effects
                      const overlapped = rows.some(
                        (o) =>
                          o.id !== i.id &&
                          o.applied_at !== null &&
                          i.applied_at !== null &&
                          o.applied_at < (i.cleared_at ?? Infinity) &&
                          i.applied_at < (o.cleared_at ?? Infinity),
                      );
                      const three = (key: 'waiting_sec' | 'queue_veh' | 'travel_sec') =>
                        m
                          ? [m.before, m.during, m.after].map((w) => value(w[key])).join(' / ')
                          : '–';
                      return (
                        <tr key={i.id} className="border-b border-border">
                          <td className="py-1">
                            {INCIDENT_LABEL[i.type]}
                            {i.type === 'RAIN' ? '' : ` on ${i.target_edge_id}`}
                            {i.automatic ? ' (automatic)' : ''}
                            {overlapped ? ' · overlapped' : ''}
                          </td>
                          <td className="text-muted">
                            {i.rejected_reason
                              ? `rejected (${i.rejected_reason})`
                              : i.applied_at === null
                                ? 'never applied'
                                : `from ${clock(i.applied_at)}${
                                    i.cleared_at === null ? '' : ` to ${clock(i.cleared_at)}`
                                  }`}
                          </td>
                          <td>{three('waiting_sec')}</td>
                          <td>{three('queue_veh')}</td>
                          <td>{three('travel_sec')}</td>
                          <td>{value(m?.added_waiting_sec)}</td>
                        </tr>
                      );
                    })}
                </tbody>
              </table>
              <p className="mt-2 text-sm text-muted">
                Added wait = average wait of trips finishing during the incident minus those
                finishing just before it. Traffic also varies by itself, so small values are noise.
                &quot;Overlapped&quot; rows share their time with another incident, so their figures
                mix both.
              </p>
            </div>
          )
        }
      </QueryState>
    </Panel>
  );
}

function DecisionLog({ runId, network }: { runId: number; network: NetworkDetail }) {
  const [offset, setOffset] = useState(0);
  const decisions = useDecisions(runId, offset);
  const names = new Map(network.junctions.map((j) => [j.id, j.name]));
  return (
    <Panel title="Controller decisions">
      <QueryState query={decisions}>
        {(page) =>
          page.total === 0 ? (
            <Empty>No decisions were recorded.</Empty>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Junction</th>
                      <th>Action</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {page.items.map((d, index) => (
                      <tr key={offset + index}>
                        <td>{clock(d.sim_time_sec)}</td>
                        <td>{names.get(d.junction_id) ?? d.junction_id}</td>
                        <td>{d.action}</td>
                        <td>{d.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager
                offset={offset}
                limit={DECISION_PAGE}
                total={page.total}
                onChange={setOffset}
              />
            </>
          )
        }
      </QueryState>
    </Panel>
  );
}
