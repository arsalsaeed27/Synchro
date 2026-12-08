/**
 * Readable road names: "Main Boulevard, eastbound, between Bazaar Chowk and School Chowk".
 * Pure functions of the geometry payload.
 */
import type { Geometry, Lane } from '@/api/types';

import type { XY } from './geometry';

type Edge = NonNullable<Geometry['edges']>[number];

const COMPASS = ['northbound', 'eastbound', 'southbound', 'westbound'] as const;

const carLane = (geometry: Geometry, edge: string): Lane | undefined =>
  geometry.lanes.find((l) => l.edge === edge && l.allow.includes('passenger'));

function direction(lane: Lane | undefined): string | null {
  const first = lane?.shape[0];
  const last = lane?.shape[lane.shape.length - 1];
  if (!first || !last) return null;
  const dx = (last[0] ?? 0) - (first[0] ?? 0);
  const dy = (last[1] ?? 0) - (first[1] ?? 0);
  const clockwiseFromNorth = (Math.atan2(dx, dy) * 180) / Math.PI;
  return COMPASS[Math.round((clockwiseFromNorth + 360) / 90) % 4] ?? null;
}

/**
 * Follow the same road past unsignalised nodes until a signalised junction. Returns that junction's
 * name (null at the edge of the map) and how many road pieces were passed on the way.
 */
function walk(
  geometry: Geometry,
  start: Edge,
  step: 'from' | 'to',
): { junction: string | null; pieces: number } {
  const signals = new Map(geometry.tls.map((t) => [t.id, t.name]));
  const edges = geometry.edges ?? [];
  let edge = start;
  let pieces = 0;
  const seen = new Set([start.id]);
  for (;;) {
    const node = step === 'from' ? edge.from_node : edge.to_node;
    const signal = signals.get(node);
    if (signal !== undefined) return { junction: signal, pieces };
    const heading = direction(carLane(geometry, edge.id));
    const next = edges.filter(
      (e) =>
        !seen.has(e.id) &&
        e.name === edge.name &&
        // not the opposite carriageway, which also touches the node at the map's edge
        direction(carLane(geometry, e.id)) === heading &&
        (step === 'from'
          ? e.to_node === node && e.from_node !== edge.to_node
          : e.from_node === node && e.to_node !== edge.from_node),
    );
    const [only] = next;
    if (!only) return { junction: null, pieces };
    seen.add(only.id);
    edge = only;
    pieces += 1;
  }
}

function describe(geometry: Geometry, id: string): { base: string; order: number } {
  const lane = carLane(geometry, id) ?? geometry.lanes.find((l) => l.edge === id);
  const edge = geometry.edges?.find((e) => e.id === id);
  const name = edge?.name ?? lane?.name ?? 'Unnamed road';
  const heading = direction(lane);
  const parts = heading ? [name, heading] : [name];
  if (!edge) return { base: parts.join(', '), order: 0 };
  const back = walk(geometry, edge, 'from');
  const ahead = walk(geometry, edge, 'to');
  if (back.junction && ahead.junction) {
    parts.push(`between ${back.junction} and ${ahead.junction}`);
  } else if (ahead.junction) {
    parts.push(`approaching ${ahead.junction}`);
  } else if (back.junction) {
    parts.push(`leaving ${back.junction}`);
  }
  return { base: parts.join(', '), order: back.pieces };
}

/**
 * Display name of every road. Pieces of one stretch share a description, so they are numbered in
 * driving order: "… (part 2 of 3)".
 */
export function roadNames(geometry: Geometry): ReadonlyMap<string, string> {
  const groups = new Map<string, { id: string; order: number }[]>();
  for (const id of new Set(geometry.lanes.map((l) => l.edge))) {
    const { base, order } = describe(geometry, id);
    groups.set(base, [...(groups.get(base) ?? []), { id, order }]);
  }
  const names = new Map<string, string>();
  for (const [base, members] of groups) {
    members.sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
    members.forEach(({ id }, i) => {
      names.set(id, members.length > 1 ? `${base} (part ${i + 1} of ${members.length})` : base);
    });
  }
  return names;
}

function distanceToSegment([px, py]: XY, [ax, ay]: XY, [bx, by]: XY): number {
  const dx = bx - ax;
  const dy = by - ay;
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

/** The road under a point (SUMO metres), or null when none is within `slack` of a lane's edge. */
export function edgeAt(geometry: Geometry, point: XY, slack = 1): string | null {
  let best: { edge: string; distance: number } | null = null;
  for (const lane of geometry.lanes) {
    if (!lane.allow.includes('passenger')) continue;
    for (let i = 1; i < lane.shape.length; i += 1) {
      const a = lane.shape[i - 1] ?? [];
      const b = lane.shape[i] ?? [];
      const distance = distanceToSegment(point, [a[0] ?? 0, a[1] ?? 0], [b[0] ?? 0, b[1] ?? 0]);
      if (distance <= lane.width / 2 + slack && (!best || distance < best.distance)) {
        best = { edge: lane.edge, distance };
      }
    }
  }
  return best?.edge ?? null;
}
