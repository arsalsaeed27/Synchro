/** A small clickable map: point at a road to read its name, click to choose it. */
import { useState } from 'react';

import type { Geometry } from '@/api/types';
import { projector, size } from '@/map/geometry';
import { roadNames } from '@/map/roadName';

interface Props {
  readonly geometry: Geometry;
  readonly selected: string;
  readonly onSelect: (edge: string) => void;
}

export function RoadPicker({ geometry, selected, onSelect }: Props) {
  const [hover, setHover] = useState<string | null>(null);
  const names = roadNames(geometry);
  const project = projector(geometry.bounds);
  const [width, height] = size(geometry.bounds);
  return (
    <figure>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-56 w-full rounded border border-border bg-bg"
        aria-label="Road map: click a road to choose it"
      >
        {geometry.lanes
          .filter((lane) => lane.allow.includes('passenger'))
          .map((lane) => (
            <polyline
              key={lane.id}
              data-edge={lane.edge}
              points={lane.shape.map((p) => project(p[0] ?? 0, p[1] ?? 0).join(',')).join(' ')}
              fill="none"
              strokeWidth={lane.width * 1.6}
              stroke={
                lane.edge === selected ? '#F2A93B' : lane.edge === hover ? '#79C0FF' : '#4a515b'
              }
              className="cursor-pointer"
              onMouseEnter={() => {
                setHover(lane.edge);
              }}
              onMouseLeave={() => {
                setHover(null);
              }}
              onClick={() => {
                onSelect(lane.edge);
              }}
            />
          ))}
      </svg>
      <figcaption className="mt-1 text-sm text-muted">
        {names.get(hover ?? selected) ?? 'Click a road on the map, or choose it from the list.'}
      </figcaption>
    </figure>
  );
}
