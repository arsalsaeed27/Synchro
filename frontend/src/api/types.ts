/** Readable names for the generated OpenAPI types. Regenerate with `npm run gen:api`. */
import type { components } from './schema';

type Schemas = components['schemas'];

// SC: immutability — server data is a snapshot: Readonly makes assigning to it a type error
// (Java: a record). Changes go through a mutation and a refetch, never through the cached object.
export type User = Readonly<Schemas['UserOut']>;
export type TokenResponse = Readonly<Schemas['TokenResponse']>;
export type Role = Schemas['Role'];
export type Network = Readonly<Schemas['NetworkOut']>;
export type NetworkDetail = Readonly<Schemas['NetworkDetail']>;
export type Geometry = Readonly<Schemas['Geometry']>;
export type Lane = Readonly<Schemas['LaneGeometry']>;
export type Scenario = Readonly<Schemas['ScenarioOut']>;
export type ScenarioCreate = Schemas['ScenarioCreate'];
export type ScenarioUpdate = Schemas['ScenarioUpdate'];
export type Incident = Readonly<Schemas['IncidentOut']>;
export type IncidentIn = Schemas['IncidentIn'];
export type IncidentType = Schemas['IncidentType'];
export type DemandType = Schemas['DemandType'];
export type ControlMode = Schemas['ControlMode'];
export type RunStatus = Schemas['RunStatus'];
export type RunSpeed = Schemas['RunSpeed'];
export type Run = Readonly<Schemas['RunOut']>;
export type RunAccepted = Readonly<Schemas['RunAccepted']>;
export type RunControl = Schemas['RunControl'];
export type RunCreate = Schemas['RunCreate'];
export type Summary = Readonly<Schemas['SummaryOut']>;
export type Decision = Readonly<Schemas['DecisionOut']>;
export type MetricRow = Readonly<Schemas['MetricOut']>;

/** The paged list shape shared by the list endpoints. */
// SC: generics — one Page<T> instead of PageRun, PageScenario ... (Java: Page<T>).
export interface Page<T> {
  readonly items: readonly T[];
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
}
export type RunOptions = Readonly<Schemas['RunOptionsOut']>;
