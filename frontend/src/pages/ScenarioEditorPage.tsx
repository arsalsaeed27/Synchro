import { useNavigate, useParams } from 'react-router-dom';

import { useNetworks, useScenario } from '@/api/hooks';
import { useCreateScenario, useUpdateScenario } from '@/api/mutations';
import type { Scenario, ScenarioCreate } from '@/api/types';
import { PageHeader } from '@/components/common';
import { QueryState } from '@/components/states';
import { toast } from '@/components/toasts';
import { draftFrom, emptyDraft } from '@/lib/scenarioForm';

import { ScenarioForm } from './ScenarioForm';

export function ScenarioEditorPage() {
  const params = useParams();
  const id = params.id === undefined ? undefined : Number(params.id);
  const scenario = useScenario(id);
  if (id === undefined) return <Editor />;
  return <QueryState query={scenario}>{(data) => <Editor scenario={data} />}</QueryState>;
}

function Editor({ scenario }: { scenario?: Scenario }) {
  const networks = useNetworks();
  const create = useCreateScenario();
  const update = useUpdateScenario(scenario?.id ?? 0);
  const navigate = useNavigate();

  const save = (body: ScenarioCreate, thenRun: boolean) => {
    const done = {
      onSuccess: (saved: Scenario) => {
        toast.success(`Scenario "${saved.name}" saved.`);
        navigate(thenRun ? `/runs/new?scenario=${saved.id}` : '/scenarios');
      },
    };
    // a failure (409 once it has runs, 422) is shown by the global mutation handler
    if (scenario) update.mutate(body, done);
    else create.mutate(body, done);
  };

  return (
    <>
      <PageHeader title={scenario ? `Edit scenario: ${scenario.name}` : 'New scenario'} />
      <QueryState query={networks}>
        {(page) => (
          <ScenarioForm
            initial={scenario ? draftFrom(scenario) : emptyDraft}
            networks={page.items}
            busy={create.isPending || update.isPending}
            onSubmit={save}
          />
        )}
      </QueryState>
    </>
  );
}
