/** TanStack Query hooks for the endpoints the UI uses. Mutations invalidate what they change. */
import { keepPreviousData, useQuery } from '@tanstack/react-query';

import { request } from './client';
import { queryKeys } from './queryKeys';
import type * as T from './types';

export interface RunFilters {
  readonly limit: number;
  readonly offset: number;
  readonly scenarioId?: number;
  readonly status?: T.RunStatus;
}

export const useNetworks = () =>
  useQuery({
    queryKey: queryKeys.networks,
    queryFn: () => request<T.Page<T.Network>>('/networks', { query: { limit: 100 } }),
  });

export const useNetwork = (id: number | undefined) =>
  useQuery({
    queryKey: queryKeys.network(id ?? 0),
    queryFn: () => request<T.NetworkDetail>(`/networks/${id}`),
    enabled: id !== undefined,
    staleTime: Infinity,
  });

export const useGeometry = (id: number | undefined) =>
  useQuery({
    queryKey: queryKeys.geometry(id ?? 0),
    queryFn: () => request<T.Geometry>(`/networks/${id}/geometry`),
    enabled: id !== undefined,
    staleTime: Infinity, // a network's geometry does not change while the app is open
  });

export const useScenarios = (limit = 500, offset = 0) =>
  useQuery({
    queryKey: queryKeys.scenarioList(limit, offset),
    queryFn: () => request<T.Page<T.Scenario>>('/scenarios', { query: { limit, offset } }),
    placeholderData: keepPreviousData,
  });

export const useScenario = (id: number | undefined) =>
  useQuery({
    queryKey: queryKeys.scenario(id ?? 0),
    queryFn: () => request<T.Scenario>(`/scenarios/${id}`),
    enabled: id !== undefined,
  });

const ACTIVE: readonly T.RunStatus[] = ['QUEUED', 'RUNNING'];

export const useRuns = (filters: RunFilters) =>
  useQuery({
    queryKey: queryKeys.runList(filters),
    queryFn: () =>
      request<T.Page<T.Run>>('/runs', {
        query: {
          limit: filters.limit,
          offset: filters.offset,
          scenario_id: filters.scenarioId,
          run_status: filters.status,
        },
      }),
    placeholderData: keepPreviousData,
    // keep the table current while something is still running
    refetchInterval: (query) =>
      query.state.data?.items.some((r) => ACTIVE.includes(r.status)) ? 3000 : false,
  });

export const useRun = (id: number) =>
  useQuery({ queryKey: queryKeys.run(id), queryFn: () => request<T.Run>(`/runs/${id}`) });

export const useIncidents = (runId: number) =>
  useQuery({
    queryKey: queryKeys.incidents(runId),
    queryFn: () => request<readonly T.Incident[]>(`/runs/${runId}/incidents`),
  });

export const DECISION_PAGE = 50;

export const useDecisions = (runId: number, offset: number) =>
  useQuery({
    queryKey: queryKeys.decisions(runId, offset),
    queryFn: () =>
      request<T.Page<T.Decision>>(`/runs/${runId}/decisions`, {
        query: { limit: DECISION_PAGE, offset },
      }),
    placeholderData: keepPreviousData,
  });

const METRIC_PAGE = 500;

/** All metric samples of a run (the endpoint pages at 500). */
export const useMetrics = (runId: number) =>
  useQuery({
    queryKey: queryKeys.metrics(runId),
    queryFn: async () => {
      const rows: T.MetricRow[] = [];
      let total = 1;
      while (rows.length < total) {
        const page = await request<T.Page<T.MetricRow>>(`/runs/${runId}/metrics`, {
          query: { limit: METRIC_PAGE, offset: rows.length },
        });
        total = page.total;
        if (page.items.length === 0) break;
        rows.push(...page.items);
      }
      return rows;
    },
  });

/** Server settings shown in the run launcher. */
export function useRunOptions() {
  return useQuery({
    queryKey: ['run-options'],
    queryFn: () => request<T.RunOptions>('/runs/options'),
    staleTime: Infinity,
  });
}
