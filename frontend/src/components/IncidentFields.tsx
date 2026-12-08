/** The inputs of one incident, shared by the scenario schedule and live injection. */
import type { Geometry, IncidentType } from '@/api/types';
import { INCIDENT_LABEL } from '@/lib/format';
import { isWeather } from '@/live/incidents';
import { defaultSeverity, takesLane, type Errors, type IncidentDraft } from '@/lib/validation';
import type { Road } from '@/map/geometry';

import { Field } from './Field';
import { RoadPicker } from './RoadPicker';

const TYPES = (Object.keys(INCIDENT_LABEL) as IncidentType[]).filter(
  (t) => !isWeather(t) && t !== 'ROAD_BLOCKAGE',
);

interface Props {
  readonly draft: IncidentDraft;
  readonly roads: readonly Road[];
  /** Given, a clickable map of the roads is shown above the fields. */
  readonly geometry?: Geometry | undefined;
  readonly errors: Errors;
  /** Scheduled incidents have a start time; live ones start now. */
  readonly scheduled: boolean;
  readonly onChange: (draft: IncidentDraft) => void;
}

export function IncidentFields(props: Props) {
  const { draft, roads, geometry, errors, scheduled, onChange } = props;
  const set = (change: Partial<IncidentDraft>) => {
    onChange({ ...draft, ...change });
  };
  const road = roads.find((r) => r.edge === draft.edge);
  const severityLabel =
    draft.type === 'DEMAND_SURGE'
      ? 'Demand multiplier'
      : draft.type === 'SPEED_RESTRICTION'
        ? 'Speed limit (km/h)'
        : draft.type === 'ACCIDENT'
          ? 'Vehicles involved'
          : draft.type === 'ROAD_WORKS'
            ? 'Stretch length (m)'
            : null;

  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {geometry && (
        <div className="sm:col-span-2">
          <RoadPicker
            geometry={geometry}
            selected={draft.edge}
            onSelect={(edge) => {
              set({ edge, lane: '' });
            }}
          />
        </div>
      )}
      <Field label="Incident type">
        {(control) => (
          <select
            {...control}
            className="input"
            value={draft.type}
            onChange={(e) => {
              const type = TYPES.find((t) => t === e.target.value) ?? 'LANE_CLOSURE';
              set({
                type,
                severity: defaultSeverity(type),
                lane: '',
                ...(type === 'ROAD_WORKS' ? { duration: '600' } : {}),
              });
            }}
          >
            {TYPES.map((type) => (
              <option key={type} value={type}>
                {INCIDENT_LABEL[type]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Road" error={errors.edge}>
        {(control) => (
          <select
            {...control}
            className="input"
            value={draft.edge}
            onChange={(e) => {
              set({ edge: e.target.value, lane: '' });
            }}
          >
            <option value="">Choose…</option>
            {roads.map((r) => (
              <option key={r.edge} value={r.edge}>
                {r.label}
              </option>
            ))}
          </select>
        )}
      </Field>
      {takesLane(draft.type) && (
        <Field label="Lane" error={errors.lane} hint="Lane 0 is the kerb (left-most) lane.">
          {(control) => (
            <select
              {...control}
              className="input"
              value={draft.lane}
              onChange={(e) => {
                set({ lane: e.target.value });
              }}
            >
              <option value="">Choose…</option>
              {road?.carLanes.map((lane) => (
                <option key={lane} value={String(lane)}>
                  Lane {lane}
                </option>
              ))}
            </select>
          )}
        </Field>
      )}
      {severityLabel && (
        <Field label={severityLabel} error={errors.severity}>
          {(control) => (
            <input
              {...control}
              className="input"
              inputMode="decimal"
              value={draft.severity}
              onChange={(e) => {
                set({ severity: e.target.value });
              }}
            />
          )}
        </Field>
      )}
      {scheduled && (
        <Field label="Starts at (s)" error={errors.start}>
          {(control) => (
            <input
              {...control}
              className="input"
              inputMode="numeric"
              value={draft.start}
              onChange={(e) => {
                set({ start: e.target.value });
              }}
            />
          )}
        </Field>
      )}
      <Field label="Lasts (s)" error={errors.duration}>
        {(control) => (
          <input
            {...control}
            className="input"
            inputMode="numeric"
            value={draft.duration}
            onChange={(e) => {
              set({ duration: e.target.value });
            }}
          />
        )}
      </Field>
    </div>
  );
}
