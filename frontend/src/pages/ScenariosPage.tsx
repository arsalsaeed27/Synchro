import { useState } from 'react';
import { Link } from 'react-router-dom';

import { useScenarios } from '@/api/hooks';
import { useDeleteScenario } from '@/api/mutations';
import { useSession } from '@/api/session';
import type { Scenario } from '@/api/types';
import { PageHeader, Pager, Panel } from '@/components/common';
import { Empty, QueryState } from '@/components/states';
import { toast } from '@/components/toasts';
import { DEMAND_LABEL } from '@/lib/format';
import { canOperate } from '@/lib/permissions';

const PAGE = 15;

export function ScenariosPage() {
  const [offset, setOffset] = useState(0);
  const scenarios = useScenarios(PAGE, offset);
  const operator = canOperate(useSession((s) => s.user?.role));

  return (
    <>
      <PageHeader title="Scenarios">
        {operator && (
          <Link className="btn-primary" to="/scenarios/new">
            New scenario
          </Link>
        )}
      </PageHeader>
      <Panel>
        <QueryState query={scenarios}>
          {(page) =>
            page.total === 0 ? (
              <Empty>No scenarios yet.</Empty>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Network</th>
                        <th>Demand</th>
                        <th>Duration</th>
                        <th>Seed</th>
                        <th>Incidents</th>
                        {operator && <th>Actions</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {page.items.map((scenario) => (
                        <Row key={scenario.id} scenario={scenario} operator={operator} />
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager offset={offset} limit={PAGE} total={page.total} onChange={setOffset} />
              </>
            )
          }
        </QueryState>
      </Panel>
    </>
  );
}

function Row({ scenario, operator }: { scenario: Scenario; operator: boolean }) {
  const [confirming, setConfirming] = useState(false);
  const remove = useDeleteScenario();
  return (
    <tr>
      <td>{scenario.name}</td>
      <td>{scenario.network_name}</td>
      <td>{DEMAND_LABEL[scenario.demand_type]}</td>
      <td>{scenario.duration_sec} s</td>
      <td>{scenario.random_seed}</td>
      <td>{scenario.incidents.length}</td>
      {operator && (
        <td>
          <div className="flex flex-wrap gap-2">
            <Link className="btn-secondary" to={`/runs/new?scenario=${scenario.id}`}>
              Run
            </Link>
            <Link className="btn-secondary" to={`/scenarios/${scenario.id}/edit`}>
              Edit
            </Link>
            <button
              type="button"
              className="btn-danger"
              disabled={remove.isPending}
              onClick={() => {
                if (!confirming) {
                  setConfirming(true);
                  return;
                }
                setConfirming(false);
                remove.mutate(scenario.id, {
                  onSuccess: () => {
                    toast.success('Scenario deleted.');
                  },
                });
              }}
              onBlur={() => {
                setConfirming(false);
              }}
            >
              {confirming ? 'Confirm delete' : 'Delete'}
            </button>
          </div>
        </td>
      )}
    </tr>
  );
}
