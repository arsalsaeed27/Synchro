/** Everything that does not move: roads, junctions, crossings, stops, school zone, one-way. */
import { memo } from 'react';
import { Arrow, Group, Layer, Line, Text } from 'react-konva';

import type { Geometry } from '@/api/types';

import { along, isFootpath, projector, slice, xy } from './geometry';
import { COLOURS } from './palette';

function StaticLayerImpl({ geometry, scale }: { geometry: Geometry; scale: number }) {
  // world units per screen pixel: text is sized in pixels, whatever the zoom
  const px = 1 / scale;
  const project = projector(geometry.bounds);
  const path = (shape: readonly (readonly number[])[]) => shape.map((p) => project(...xy(p)));
  const lanes = new Map(geometry.lanes.map((lane) => [lane.id, lane]));
  const oneWayDone = new Set<string>();

  return (
    <Layer listening={false}>
      {geometry.lanes.map((lane) => (
        <Line
          key={lane.id}
          points={path(lane.shape).flat()}
          stroke={isFootpath(lane.allow) ? COLOURS.footpath : COLOURS.asphalt}
          strokeWidth={Math.max(1, lane.width - 0.3)}
        />
      ))}
      {geometry.junctions.map((junction) => (
        <Line
          key={junction.id}
          points={path(junction.shape).flat()}
          closed
          fill={COLOURS.junction}
        />
      ))}
      {geometry.lanes
        .filter((lane) => lane.school_zone && !isFootpath(lane.allow))
        .map((lane) => (
          <Line
            key={`school-${lane.id}`}
            points={path(lane.shape).flat()}
            stroke={COLOURS.info}
            strokeWidth={lane.width - 1}
            opacity={0.25}
            dash={[4, 3]}
          />
        ))}
      {geometry.crossings.map((crossing, i) => (
        <Line
          key={`crossing-${i}`}
          points={path(crossing.shape).flat()}
          stroke={COLOURS.text}
          strokeWidth={crossing.width}
          dash={[0.6, 0.9]}
          opacity={0.6}
        />
      ))}
      {geometry.lanes
        .filter((lane) => lane.one_way && !isFootpath(lane.allow))
        .map((lane) => {
          // one arrow per street, on its first lane, pointing the way traffic drives
          if (oneWayDone.has(lane.edge)) return null;
          oneWayDone.add(lane.edge);
          const shape = path(lane.shape);
          const { point, angle } = along(shape, 20);
          const [x, y] = point;
          return (
            <Arrow
              key={`oneway-${lane.id}`}
              points={[x - 5 * Math.cos(angle), y - 5 * Math.sin(angle), x, y]}
              stroke={COLOURS.text}
              fill={COLOURS.text}
              strokeWidth={0.8}
              pointerLength={2.5}
              pointerWidth={2.5}
            />
          );
        })}
      {geometry.bus_stops.map((stop) => {
        const lane = lanes.get(stop.lane);
        if (!lane) return null;
        const part = slice(path(lane.shape), stop.start, stop.end);
        const [x, y] = part[0] ?? [0, 0];
        return (
          <Group key={stop.id}>
            <Line points={part.flat()} stroke={COLOURS.info} strokeWidth={lane.width * 0.6} />
            <Text x={x} y={y + 3} text="STOP" fontSize={9 * px} fill={COLOURS.info} />
          </Group>
        );
      })}
      {geometry.junctions
        .filter((junction) => junction.tls_id && junction.name)
        .map((junction) => {
          const points = path(junction.shape);
          const x = points.reduce((sum, p) => sum + p[0], 0) / points.length;
          const top = Math.min(...points.map((p) => p[1]));
          return (
            <Text
              key={`name-${junction.id}`}
              x={x + 12}
              y={top - 14 * px}
              text={junction.name ?? ''}
              fontSize={12 * px}
              fill={COLOURS.marking}
            />
          );
        })}
    </Layer>
  );
}

export const StaticLayer = memo(StaticLayerImpl);
