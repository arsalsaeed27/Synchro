/** Recharts with the app's colours. */
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { clock } from '@/lib/format';

export interface Series {
  readonly key: string;
  readonly label: string;
}

/** Categorical colours, deliberately not red/amber/green (reserved for traffic state). */
const SERIES_COLOURS = ['#79C0FF', '#D2A8FF', '#56D4DD', '#C9A27E', '#E6EDF3', '#A5B4FC'];

const AXIS = { stroke: '#9AA4B2', fontSize: 12 } as const;
const TOOLTIP = {
  contentStyle: { background: '#1F252D', border: '1px solid #262D36', borderRadius: 8 },
} as const;

const colour = (index: number) => SERIES_COLOURS[index % SERIES_COLOURS.length] ?? '#79C0FF';

export function TimeChart({
  title,
  data,
  series,
  height = 220,
}: {
  title: string;
  data: readonly object[];
  series: readonly Series[];
  height?: number;
}) {
  return (
    <figure>
      <figcaption className="mb-1 text-sm text-muted">{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data as object[]}>
          <CartesianGrid stroke="#262D36" />
          <XAxis dataKey="t" tickFormatter={clock} {...AXIS} />
          <YAxis width={36} {...AXIS} />
          <Tooltip {...TOOLTIP} labelFormatter={(t: number) => clock(t)} />
          {series.length > 1 && <Legend />}
          {series.map((s, i) => (
            <Line
              key={s.key}
              dataKey={s.key}
              name={s.label}
              stroke={colour(i)}
              dot={false}
              isAnimationActive={false}
              connectNulls
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}

export function GroupedBars({
  title,
  data,
  series,
  height = 220,
}: {
  title: string;
  data: readonly object[];
  series: readonly Series[];
  height?: number;
}) {
  return (
    <figure>
      <figcaption className="mb-1 text-sm text-muted">{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data as object[]}>
          <CartesianGrid stroke="#262D36" vertical={false} />
          <XAxis dataKey="name" {...AXIS} />
          <YAxis width={44} {...AXIS} />
          <Tooltip {...TOOLTIP} cursor={{ fill: '#262D36' }} />
          <Legend />
          {series.map((s, i) => (
            <Bar
              key={s.key}
              dataKey={s.key}
              name={s.label}
              fill={colour(i)}
              isAnimationActive={false}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}
