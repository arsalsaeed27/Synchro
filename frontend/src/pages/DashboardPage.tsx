import { Link } from 'react-router-dom';

import { useNetworks, useRuns, useScenarios } from '@/api/hooks';
import { useSession } from '@/api/session';
import { PageHeader, Panel, Stat } from '@/components/common';
import { NetworkSummary } from '@/components/NetworkSummary';
import { RunTable } from '@/components/RunTable';
import { Empty, QueryState } from '@/components/states';
import { MODE_LABEL, number } from '@/lib/format';
import { canOperate } from '@/lib/permissions';

export function DashboardPage() {
  const operator = canOperate(useSession((s) => s.user?.role));
  const recent = useRuns({ limit: 6, offset: 0 });
  const running = useRuns({ limit: 1, offset: 0, status: 'RUNNING' });
  const completed = useRuns({ limit: 1, offset: 0, status: 'COMPLETED' });
  const scenarios = useScenarios(1, 0);
  const networks = useNetworks();
  const latest = completed.data?.items[0];

  return (
    <>
      <PageHeader title="Dashboard">
        {operator && (
          <>
            <Link className="btn-secondary" to="/scenarios/new">
              New scenario
            </Link>
            <Link className="btn-primary" to="/runs/new">
              Start a run
            </Link>
          </>
        )}
      </PageHeader>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Runs" value={recent.data?.total ?? '…'} />
        <Stat label="Running now" value={running.data?.total ?? '…'} />
        <Stat label="Scenarios" value={scenarios.data?.total ?? '…'} />
        <Stat label="Networks" value={networks.data?.total ?? '…'} />
      </div>
      {latest?.summary && (
        <Panel
          title={`Latest completed run: ${latest.scenario_name} (${MODE_LABEL[latest.control_mode]})`}
          className="mb-4"
        >
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Average wait" value={`${number(latest.summary.avg_waiting_time_sec)} s`} />
            <Stat label="Average queue" value={number(latest.summary.avg_queue_length)} />
            <Stat label="Throughput (veh/h)" value={number(latest.summary.throughput_veh, 0)} />
            <Stat
              label="Average travel time"
              value={`${number(latest.summary.avg_travel_time_sec)} s`}
            />
          </div>
          <Link className="link mt-3 inline-block" to={`/results/${latest.id}`}>
            Open results
          </Link>
        </Panel>
      )}
      <Panel title="Recent runs" className="mb-4">
        <QueryState query={recent}>
          {(page) =>
            page.items.length === 0 ? <Empty>No runs yet.</Empty> : <RunTable runs={page.items} />
          }
        </QueryState>
      </Panel>
      <Panel title="Networks">
        <QueryState query={networks}>
          {(page) => (
            <div className="grid gap-3 md:grid-cols-3">
              {page.items.map((network) => (
                <div key={network.id} className="rounded-lg border border-border bg-raised p-3">
                  <NetworkSummary network={network} />
                </div>
              ))}
            </div>
          )}
        </QueryState>
      </Panel>
    </>
  );
}
