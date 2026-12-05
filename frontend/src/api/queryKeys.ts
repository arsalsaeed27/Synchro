/** Every TanStack Query key in one place, so invalidation cannot drift from the queries. */
export const queryKeys = {
  networks: ['networks'] as const,
  network: (id: number) => ['networks', id] as const,
  geometry: (id: number) => ['networks', id, 'geometry'] as const,
  scenarios: ['scenarios'] as const,
  scenarioList: (limit: number, offset: number) => ['scenarios', 'list', limit, offset] as const,
  scenario: (id: number) => ['scenarios', id] as const,
  runs: ['runs'] as const,
  runList: (filters: object) => ['runs', 'list', filters] as const,
  run: (id: number) => ['runs', id] as const,
  incidents: (runId: number) => ['runs', runId, 'incidents'] as const,
  decisions: (runId: number, offset: number) => ['runs', runId, 'decisions', offset] as const,
  metrics: (runId: number) => ['runs', runId, 'metrics'] as const,
};
