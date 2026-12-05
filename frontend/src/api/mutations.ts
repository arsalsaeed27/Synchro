/** Requests that change something; each invalidates the queries it makes stale. */
import { useMutation, useQueryClient } from '@tanstack/react-query';

import { request } from './client';
import { queryKeys } from './queryKeys';
import type * as T from './types';

export const useLogin = () =>
  useMutation({
    meta: { quiet: true },
    mutationFn: (body: { username: string; password: string }) =>
      request<T.TokenResponse>('/auth/login', { method: 'POST', body }),
  });

// SC: generics — variables (V) and result (R) are carried through to every caller.
function useInvalidating<V, R>(
  run: (variables: V) => Promise<R>,
  keys: readonly unknown[][],
  /** quiet: the caller shows the error itself, so the global toast is skipped. */
  quiet = false,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    meta: { quiet },
    onSuccess: () => Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}

export const useCreateScenario = () =>
  useInvalidating(
    (body: T.ScenarioCreate) => request<T.Scenario>('/scenarios', { method: 'POST', body }),
    [[...queryKeys.scenarios]],
  );

export const useUpdateScenario = (id: number) =>
  useInvalidating(
    (body: T.ScenarioUpdate) => request<T.Scenario>(`/scenarios/${id}`, { method: 'PATCH', body }),
    [[...queryKeys.scenarios]],
  );

export const useDeleteScenario = () =>
  useInvalidating(
    (id: number) => request<undefined>(`/scenarios/${id}`, { method: 'DELETE' }),
    [[...queryKeys.scenarios]],
  );

export const useStartRun = () =>
  useInvalidating(
    (body: T.RunCreate) => request<T.RunAccepted>('/runs', { method: 'POST', body }),
    [[...queryKeys.runs]],
    true,
  );

export const useControlRun = (id: number) =>
  useInvalidating(
    (body: T.RunControl) => request<T.Run>(`/runs/${id}`, { method: 'PATCH', body }),
    [[...queryKeys.run(id)]],
  );

export const useStopRun = (id: number) =>
  useInvalidating(
    () => request<T.RunAccepted>(`/runs/${id}`, { method: 'DELETE' }),
    [[...queryKeys.runs]],
  );

export const useInjectIncident = (runId: number) =>
  useInvalidating(
    (body: T.IncidentIn) =>
      request<T.Incident>(`/runs/${runId}/incidents`, { method: 'POST', body }),
    [[...queryKeys.incidents(runId)]],
  );

export const useClearIncident = (runId: number) =>
  useInvalidating(
    (id: number) => request<undefined>(`/incidents/${id}`, { method: 'DELETE' }),
    [[...queryKeys.incidents(runId)]],
  );
