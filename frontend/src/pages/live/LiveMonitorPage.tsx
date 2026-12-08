/** Watch and control one run. */
import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { request } from '@/api/client';
import { useGeometry, useIncidents, useRun, useScenario } from '@/api/hooks';
import { useSession } from '@/api/session';
import type { Geometry, Incident, Run } from '@/api/types';
import { PageHeader, Panel, StatusPill } from '@/components/common';
import { Loading, QueryState } from '@/components/states';
import { wallClock } from '@/lib/clock';
import { MODE_LABEL, clock } from '@/lib/format';
import { weatherText } from '@/lib/weatherText';
import { canOperate } from '@/lib/permissions';
import { displayStatus } from '@/lib/runStatus';
import { currentIncidents } from '@/live/incidents';
import { useLive } from '@/live/store';
import { useRunStream } from '@/live/useRunStream';
import { useSampled } from '@/live/useSampled';
import { VIEW_MODES, type ViewMode } from '@/map/viewModes';
import { NavigationToolbar } from '@/navigation/NavigationToolbar';
import { locateIncident } from '@/navigation/incidentLocation';
import { buildPlaces } from '@/navigation/places';
import { useNavigation } from '@/navigation/store';
import { placeSummary } from '@/three/scene/sites';
import { CRASHED } from '@/three/webgl';

import { IncidentList, InjectPanel, RunControls } from './controls';
import { ScenarioLine } from './ScenarioLine';
import { DecisionFeed, KpiPanel, LiveCharts, SignalPanel } from './panels';
import { ViewBoundary } from './ViewBoundary';

export function LiveMonitorPage() {
  const runId = Number(useParams().id);
  const run = useRun(runId);
  return <QueryState query={run}>{(data) => <Loaded key={data.id} run={data} />}</QueryState>;
}

function Loaded({ run }: { run: Run }) {
  const geometry = useGeometry(run.network_id);
  const incidents = useIncidents(run.id);
  useRunStream(run.id);
  // camera requests belong to this run's page
  useEffect(() => {
    useNavigation.getState().reset();
    return () => {
      useNavigation.getState().reset();
    };
  }, [run.id]);
  return (
    <>
      {!geometry.data && <NavigationToolbar places={undefined} />}
      <QueryState query={geometry}>
        {(data) => (
          <Monitor
            run={run}
            geometry={data}
            stored={incidents.data ?? []}
            incidentsReady={incidents.data !== undefined}
          />
        )}
      </QueryState>
    </>
  );
}

const clockNow = (s: ReturnType<typeof useLive.getState>) => Math.floor(s.t);
const ambulanceNow = (s: ReturnType<typeof useLive.getState>) =>
  s.current?.snapshot.vehicles.some((v) => v.type === 'ambulance') ?? false;

function SimClock({ duration }: { duration: number }) {
  const t = useSampled(clockNow);
  return (
    <span className="text-sm text-muted" aria-label="Simulation clock">
      {clock(t)} / {clock(duration)}
    </span>
  );
}

/** The control mode in force at this moment of the run. */
function ActiveMode({ run }: { run: Run }) {
  const t = useSampled(clockNow);
  const now = [...run.mode_schedule].reverse().find((m) => m.from_sec <= t)?.mode;
  const resting = run.control_mode === 'ADAPTIVE' && now === 'FIXED_TIMER';
  return <span>{resting ? 'Fixed timer (low demand)' : MODE_LABEL[now ?? run.control_mode]}</span>;
}

function ConnectionBanner() {
  const connection = useLive((s) => s.connection);
  const note = useLive((s) => s.note);
  if (connection === 'open' || connection === 'ended') return null;
  return (
    <p role="status" className="mb-3 rounded-lg border border-accent p-3 text-accent">
      {connection === 'connecting' ? 'Connecting to the live stream…' : note}
    </p>
  );
}

function EndBanner({ runId }: { runId: number }) {
  const end = useLive((s) => s.end);
  if (!end) return null;
  const { label } = displayStatus({ status: end.status, error_message: end.error });
  return (
    <div role="status" className="panel mb-3 flex flex-wrap items-center gap-3">
      <p className="flex-1">
        <strong>Run {label.toLowerCase()}.</strong>{' '}
        {label === 'Failed' ? (end.error ?? 'No reason was given.') : ''}
      </p>
      <Link className="btn-primary" to={`/results/${runId}`}>
        View results
      </Link>
    </div>
  );
}

function Monitor({
  run,
  geometry,
  stored,
  incidentsReady,
}: {
  run: Run;
  geometry: Geometry;
  stored: readonly Incident[];
  incidentsReady: boolean;
}) {
  const operator = canOperate(useSession((s) => s.user?.role));
  const scenario = useScenario(run.scenario_id);
  const liveStatus = useLive((s) => s.status);
  const livePaused = useLive((s) => s.paused);
  const liveSpeed = useLive((s) => s.speed);
  const liveIncidents = useLive((s) => s.incidents);
  const ended = useLive((s) => s.end);
  const [modeId, setModeId] = useState(VIEW_MODES[0].id);
  const [viewNotice, setViewNotice] = useState('');
  // switching views only swaps this component: the run and its WebSocket belong to the page
  const choose = (mode: ViewMode) => {
    const reason = mode.unavailable?.() ?? null;
    setViewNotice(reason ?? '');
    if (!reason && mode.id !== modeId) {
      // the new view has its own camera: old requests and "back" do not apply to it
      useNavigation.getState().reset();
      setModeId(mode.id);
    }
  };
  const fallBack = useCallback((reason: string) => {
    setViewNotice(reason);
    useNavigation.getState().reset();
    setModeId(VIEW_MODES[0].id);
  }, []);

  const status = liveStatus ?? run.status;
  const paused = liveStatus ? livePaused : run.paused;
  const speed = liveSpeed || run.speed;
  const active = status === 'QUEUED' || status === 'RUNNING';
  const incidents = currentIncidents(stored, liveIncidents);
  const places = useMemo(() => buildPlaces(geometry), [geometry]);
  const reportView = useCallback(
    (view: { x: number; y: number; radius: number }) => {
      // best effort: a missed report only means no extra chance for a moment
      void request(`/runs/${run.id}/view`, { method: 'PUT', body: view }).catch(() => undefined);
    },
    [run.id],
  );
  const selected = useNavigation((s) => s.selected);
  const go = useNavigation((s) => s.go);
  const hasAmbulance = useSampled(ambulanceNow);
  // only whether there is a place to go: the view reads the exact position when it jumps
  const canLocate = (incident: (typeof incidents)[number]) =>
    locateIncident(geometry, incident, hasAmbulance ? { x: 0, y: 0, angle: 0 } : null) !== null;
  const edgeKey = incidents
    .filter((i) => i.state === 'active')
    .map((i) => i.edge)
    .sort()
    .join(' ');
  // a new Set only when the edges change, so the map does not rebuild on every render
  const incidentEdges = useMemo(() => new Set(edgeKey.split(' ').filter(Boolean)), [edgeKey]);
  const { View } = VIEW_MODES.find((m) => m.id === modeId) ?? VIEW_MODES[0];

  return (
    <>
      <ScenarioLine
        scenario={run.scenario_name}
        map={run.network_name}
        hours={`${wallClock(run.start_time, 0)} to ${wallClock(run.start_time, run.duration_sec)}`}
      />
      <p className="mb-1 text-sm text-muted">{weatherText(run)}</p>
      {placeSummary(geometry) && (
        <p className="mb-1 text-sm text-muted">Setup: {placeSummary(geometry)}</p>
      )}
      <PageHeader title={`Run ${run.id}`}>
        {operator && active && !ended && (
          <RunControls runId={run.id} paused={paused} speed={speed} />
        )}
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-3 text-sm text-muted">
        <StatusPill run={{ status, paused, error_message: ended?.error ?? run.error_message }} />
        <ActiveMode run={run} />
        {scenario.data && <span>seed {scenario.data.random_seed}</span>}
        <SimClock duration={run.duration_sec} />
      </div>
      <ConnectionBanner />
      <EndBanner runId={run.id} />
      <KpiPanel />
      <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex min-w-0 flex-col gap-3">
          <Panel>
            <div className="mb-2 flex flex-wrap items-center gap-3">
              <div className="flex gap-1" role="group" aria-label="View">
                {VIEW_MODES.map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    className={mode.id === modeId ? 'btn-primary' : 'btn-secondary'}
                    aria-pressed={mode.id === modeId}
                    onClick={() => {
                      choose(mode);
                    }}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
              <NavigationToolbar places={places} showAutoFocus={modeId === '3d'} />
            </div>
            {viewNotice && (
              <p role="alert" className="mb-2 rounded-lg border border-accent p-3 text-accent">
                {viewNotice}
              </p>
            )}
            <ViewBoundary
              key={modeId}
              onError={() => {
                fallBack(CRASHED);
              }}
            >
              <Suspense fallback={<Loading label="Loading the view…" />}>
                <View
                  geometry={geometry}
                  incidentEdges={incidentEdges}
                  incidents={incidents}
                  incidentsReady={incidentsReady}
                  onUnavailable={fallBack}
                  startTime={run.start_time}
                  weather={run.weather_periods}
                  onView={operator && status === 'RUNNING' && !ended ? reportView : undefined}
                />
              </Suspense>
            </ViewBoundary>
          </Panel>
          <LiveCharts geometry={geometry} />
        </div>
        <aside className="flex flex-col gap-3">
          <SignalPanel geometry={geometry} />
          <IncidentList
            runId={run.id}
            incidents={incidents}
            canClear={operator && !ended}
            canLocate={canLocate}
            selected={selected}
            onLocate={(id) => {
              go({ kind: 'incident', id });
            }}
          />
          {operator && status === 'RUNNING' && !ended && (
            <InjectPanel runId={run.id} geometry={geometry} />
          )}
          <DecisionFeed />
        </aside>
      </div>
    </>
  );
}
