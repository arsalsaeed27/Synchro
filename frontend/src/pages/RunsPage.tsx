import { useState } from 'react';

import { useRuns } from '@/api/hooks';
import type { RunStatus } from '@/api/types';
import { PageHeader, Pager, Panel } from '@/components/common';
import { Field } from '@/components/Field';
import { RunTable } from '@/components/RunTable';
import { Empty, QueryState } from '@/components/states';

const PAGE = 15;
const STATUSES: readonly RunStatus[] = ['QUEUED', 'RUNNING', 'COMPLETED', 'FAILED'];
const LABELS: Readonly<Record<RunStatus, string>> = {
  QUEUED: 'Queued',
  RUNNING: 'Running',
  COMPLETED: 'Completed',
  FAILED: 'Failed or stopped',
};

export function RunsPage() {
  const [offset, setOffset] = useState(0);
  const [status, setStatus] = useState<RunStatus | undefined>();
  const runs = useRuns({ limit: PAGE, offset, ...(status ? { status } : {}) });

  return (
    <>
      <PageHeader title="Run history" />
      <Panel>
        <div className="mb-3 max-w-xs">
          <Field label="Status">
            {(control) => (
              <select
                {...control}
                className="input"
                value={status ?? ''}
                onChange={(e) => {
                  setStatus(STATUSES.find((s) => s === e.target.value));
                  setOffset(0);
                }}
              >
                <option value="">All</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {LABELS[s]}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        <QueryState query={runs}>
          {(page) =>
            page.total === 0 ? (
              <Empty>No runs to show.</Empty>
            ) : (
              <>
                <RunTable runs={page.items} />
                <Pager offset={offset} limit={PAGE} total={page.total} onChange={setOffset} />
              </>
            )
          }
        </QueryState>
      </Panel>
    </>
  );
}
