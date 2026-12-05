/** Side panels of the Live Monitor. They sample the store a few times a second. */
import type { Geometry } from '@/api/types';
import { Panel, Stat } from '@/components/common';
import { TimeChart } from '@/components/charts';
import { Empty } from '@/components/states';
import { clock, number } from '@/lib/format';
import { useSampled } from '@/live/useSampled';
import type { useLive } from '@/live/store';
import { STAGE_COLOURS } from '@/map/palette';

type State = ReturnType<typeof useLive.getState>;
const kpisNow = (s: State) => s.current?.snapshot.kpis;
const signalsNow = (s: State) => s.current?.snapshot.signals;
const decisionsNow = (s: State) => s.decisions;
const kpiSeries = (s: State) => s.kpis;
const queueSeries = (s: State) => s.queues;

export function KpiPanel() {
  const kpis = useSampled(kpisNow, 500);
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
      <Stat label="Average wait" value={kpis ? `${number(kpis.avg_wait)} s` : '—'} />
      <Stat label="Queued now" value={kpis?.queued ?? '—'} />
      <Stat label="Throughput (veh/h)" value={kpis ? number(kpis.throughput_vph, 0) : '—'} />
      <Stat label="Vehicles" value={kpis?.vehicles ?? '—'} />
    </div>
  );
}

const STAGE_NAMES = { G: 'Green', Y: 'Yellow', R: 'All red' } as const;

export function SignalPanel({ geometry }: { geometry: Geometry }) {
  const signals = useSampled(signalsNow);
  return (
    <Panel title="Signals">
      <ul className="flex flex-col gap-1 text-sm">
        {geometry.tls.map((tls) => {
          const signal = signals?.[tls.id];
          return (
            <li key={tls.id} className="flex items-center gap-2">
              <span
                className="h-3 w-3 rounded-full"
                style={{ backgroundColor: signal ? STAGE_COLOURS[signal.stage] : '#9AA4B2' }}
              />
              <span className="flex-1">{tls.name}</span>
              <span className="text-muted">
                {signal
                  ? `${signal.phase} · ${STAGE_NAMES[signal.stage]} ${Math.round(signal.elapsed)} s`
                  : 'waiting'}
              </span>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

const ACTION_COLOURS: Readonly<Record<string, string>> = {
  SWITCH: 'text-accent',
  EXTEND: 'text-info',
};

export function DecisionFeed() {
  const decisions = useSampled(decisionsNow, 500);
  return (
    <Panel title="Controller decisions">
      {decisions.length === 0 ? (
        <Empty>Decisions appear here as the controller takes them.</Empty>
      ) : (
        <ol className="max-h-80 overflow-y-auto text-sm" aria-label="Decision log">
          {decisions.map((d) => (
            <li key={d.seq} className="border-b border-border py-1">
              <span className="text-muted">{clock(d.t)}</span> · {d.junction} ·{' '}
              <span className={ACTION_COLOURS[d.action] ?? 'text-muted'}>{d.action}</span>
              <p className="text-muted">{d.reason}</p>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

export function LiveCharts({ geometry }: { geometry: Geometry }) {
  const kpis = useSampled(kpiSeries, 1000);
  const queues = useSampled(queueSeries, 1000);
  return (
    <Panel title="Metrics over time">
      <div className="grid gap-4 xl:grid-cols-3">
        <TimeChart
          title="Queue per junction (last 10 minutes)"
          data={queues.map((p) => ({ t: p.t, ...p.queues }))}
          series={geometry.tls.map((tls) => ({ key: tls.id, label: tls.name }))}
        />
        <TimeChart
          title="Average wait (s)"
          data={kpis}
          series={[{ key: 'avgWait', label: 'Average wait' }]}
        />
        <TimeChart
          title="Vehicles queued and on the road"
          data={kpis}
          series={[
            { key: 'queued', label: 'Queued' },
            { key: 'vehicles', label: 'On the road' },
          ]}
        />
      </div>
    </Panel>
  );
}
