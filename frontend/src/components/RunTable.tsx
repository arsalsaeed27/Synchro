import { Link } from 'react-router-dom';

import type { Run } from '@/api/types';
import { MODE_LABEL, dateTime, number } from '@/lib/format';
import { runPath } from '@/lib/runStatus';

import { StatusPill } from './common';

export function RunTable({ runs }: { runs: readonly Run[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            <th>Run</th>
            <th>Scenario</th>
            <th>Network</th>
            <th>Mode</th>
            <th>Status</th>
            <th>Average wait</th>
            <th>Created</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id}>
              <td>
                <Link className="link" to={runPath(run)}>
                  Run {run.id}
                </Link>
              </td>
              <td>{run.scenario_name}</td>
              <td>{run.network_name}</td>
              <td>{MODE_LABEL[run.control_mode]}</td>
              <td>
                <StatusPill run={run} />
              </td>
              <td>{run.summary ? `${number(run.summary.avg_waiting_time_sec)} s` : '—'}</td>
              <td>{dateTime(run.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
