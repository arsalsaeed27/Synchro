/**
 * What each vehicle type looks like. Adding a type means adding one entry to VEHICLES; the
 * renderer only knows the VehicleModel interface.
 *
 * Model coordinates: the nose points to -z, z = 0 is the front bumper (the position SUMO reports)
 * and the body extends towards +z; y is up, x is to the right.
 */
import { VEHICLE_SIZE } from '@/map/palette';

export type Triple = readonly [number, number, number];

export interface Part {
  readonly shape: 'box' | 'wheel';
  /** Box: width, height, length. Wheel: radius, thickness, unused. */
  readonly size: Triple;
  readonly at: Triple;
  /** Null: painted in the colour of the individual vehicle. */
  readonly colour: string | null;
}

// SC: interfaces / abstraction — the renderer depends on this contract only, never on a concrete
// vehicle (Java: `interface VehicleModel`).
export interface VehicleModel {
  readonly length: number;
  readonly width: number;
  /** Most vehicles of this type drawn at once. */
  readonly capacity: number;
  readonly paints: readonly [string, ...string[]];
  /** The body; `detail` false gives the cheaper model of the Low setting. */
  parts: (detail: boolean) => readonly Part[];
  /** Brake lights (lit brighter while braking or stopped). */
  readonly rearLights: readonly Part[];
  /** Flashing roof lights, in two alternating groups; null for ordinary vehicles. */
  readonly beacons: readonly [Part, Part] | null;
}

const GLASS = '#26384a';
const TYRE = '#17181a';

const box = (size: Triple, at: Triple, colour: string | null = null): Part => ({
  shape: 'box',
  size,
  at,
  colour,
});

function wheels(width: number, radius: number, ...along: number[]): Part[] {
  return along.flatMap((z) =>
    [-1, 1].map((side): Part => ({
      shape: 'wheel',
      size: [radius, 0.28, 0],
      at: [(side * (width - 0.2)) / 2, radius, z],
      colour: TYRE,
    })),
  );
}

const tail = (length: number, width: number, y: number): Part[] =>
  [-1, 1].map((side) => box([width * 0.22, 0.18, 0.08], [side * width * 0.3, y, length + 0.02]));

interface Spec {
  readonly capacity: number;
  readonly paints: readonly [string, ...string[]];
  /** The few boxes that make the silhouette. */
  readonly body: (length: number, width: number) => readonly Part[];
  /** Extra parts of the High setting: windows, wheels, trim. */
  readonly extras: (length: number, width: number) => readonly Part[];
  readonly tailHeight?: number;
  readonly beacons?: (length: number, width: number) => readonly [Part, Part];
}

// SC: polymorphism — each entry supplies its own `parts`; the caller invokes the same method on
// every model and gets that type's shape.
function model(kind: keyof typeof VEHICLE_SIZE, spec: Spec): VehicleModel {
  const [length = 4.5, width = 1.8] = VEHICLE_SIZE[kind] ?? [];
  return {
    length,
    width,
    capacity: spec.capacity,
    paints: spec.paints,
    parts: (detail) =>
      detail
        ? [...spec.body(length, width), ...spec.extras(length, width)]
        : spec.body(length, width),
    rearLights: tail(length, width, spec.tailHeight ?? 0.85),
    beacons: spec.beacons?.(length, width) ?? null,
  };
}

const CAR_PAINTS = ['#f4f4f4', '#c9ccd1', '#2a2f36', '#b3261e', '#2b5ea7', '#8a8f96'] as const;

export const VEHICLE_KINDS = [
  'car',
  'wagon',
  'rickshaw',
  'motorcycle',
  'bus',
  'truck',
  'ambulance',
  'breakdown',
  'wreck',
] as const;

export type VehicleKind = (typeof VEHICLE_KINDS)[number];

// SC: dynamic dispatch — the type name from the stream picks the implementation at run time.
export const VEHICLES: Readonly<Record<VehicleKind, VehicleModel>> = {
  car: model('car', {
    capacity: 600,
    paints: CAR_PAINTS,
    body: (l, w) => [
      box([w, 0.8, l], [0, 0.75, l / 2]),
      box([w * 0.9, 0.65, l * 0.5], [0, 1.45, l * 0.55]),
    ],
    extras: (l, w) => [
      box([w * 0.92, 0.45, l * 0.52], [0, 1.45, l * 0.55], GLASS),
      ...wheels(w, 0.36, l * 0.18, l * 0.8),
    ],
  }),
  wagon: model('wagon', {
    capacity: 150,
    paints: ['#f4f4f4', '#e8e8e8', '#d8dde3'],
    body: (l, w) => [box([w, 1.6, l], [0, 1.15, l / 2])],
    extras: (l, w) => [
      box([w + 0.02, 0.55, l * 0.8], [0, 1.5, l * 0.45], GLASS),
      ...wheels(w, 0.38, l * 0.18, l * 0.8),
    ],
  }),
  rickshaw: model('rickshaw', {
    capacity: 250,
    paints: ['#2e8b57', '#f2c94c', '#2f7ed8'],
    body: (l, w) => [
      box([w, 0.85, l], [0, 0.8, l / 2]),
      box([w * 0.95, 0.14, l * 0.8], [0, 1.85, l * 0.55], '#1b1d20'),
    ],
    extras: (l, w) => [
      box([w * 0.8, 0.6, 0.08], [0, 1.45, l * 0.12], GLASS),
      box([0.08, 0.7, 0.08], [-w * 0.42, 1.45, l * 0.9], '#1b1d20'),
      box([0.08, 0.7, 0.08], [w * 0.42, 1.45, l * 0.9], '#1b1d20'),
      ...wheels(w, 0.28, l * 0.8),
    ],
  }),
  motorcycle: model('motorcycle', {
    capacity: 600,
    paints: ['#3b6ea5', '#8b5a2b', '#dddddd', '#b3261e'],
    body: (l, w) => [
      box([w * 0.45, 0.45, l * 0.85], [0, 0.6, l / 2], '#222428'),
      box([w * 0.6, 0.8, 0.45], [0, 1.25, l * 0.55]),
    ],
    extras: (l) => [
      box([0.32, 0.32, 0.32], [0, 1.85, l * 0.55], '#e8e8e8'),
      box([0.18, 0.55, 0.55], [0, 0.3, l * 0.14], TYRE),
      box([0.18, 0.55, 0.55], [0, 0.3, l * 0.86], TYRE),
    ],
    tailHeight: 0.7,
  }),
  bus: model('bus', {
    capacity: 80,
    paints: ['#d94b3d', '#2f7ed8', '#f2a93b'],
    body: (l, w) => [box([w, 2.5, l], [0, 1.75, l / 2])],
    extras: (l, w) => [
      box([w + 0.03, 0.75, l * 0.86], [0, 2.3, l * 0.5], GLASS),
      box([w * 0.9, 1.1, 0.05], [0, 2.15, -0.01], GLASS),
      ...wheels(w, 0.5, l * 0.18, l * 0.82),
    ],
    tailHeight: 1.1,
  }),
  truck: model('truck', {
    capacity: 80,
    paints: ['#c9a27e', '#a0522d', '#4a6fa5'],
    body: (l, w) => [
      box([w, 1.9, 2], [0, 1.55, 1]),
      box([w, 2.2, l - 2.4], [0, 1.75, (l + 2.4) / 2], '#b9bec6'),
    ],
    extras: (l, w) => [
      box([w + 0.03, 0.6, 1.2], [0, 2.05, 0.7], GLASS),
      ...wheels(w, 0.5, 1, l * 0.65, l * 0.86),
    ],
    tailHeight: 0.9,
  }),
  breakdown: model('breakdown', {
    capacity: 12,
    paints: ['#f2b01e'],
    body: (l, w) => [
      box([w, 0.8, l], [0, 0.75, l / 2]),
      box([w * 0.9, 0.65, l * 0.5], [0, 1.45, l * 0.55]),
      box([w * 0.9, 0.08, 1.1], [0, 1.5, l * 0.12], '#3a3d42'), // raised bonnet
    ],
    extras: (l, w) => [
      box([w * 0.92, 0.45, l * 0.52], [0, 1.45, l * 0.55], GLASS),
      ...wheels(w, 0.36, l * 0.18, l * 0.8),
    ],
  }),
  wreck: model('wreck', {
    capacity: 24,
    paints: ['#7a1f16', '#4b4f55', '#8c6a12'],
    body: (l, w) => [
      box([w, 0.7, l * 0.85], [0, 0.7, l * 0.55]),
      box([w * 0.9, 0.5, l * 0.45], [0, 1.25, l * 0.6]),
      box([w * 0.75, 0.35, l * 0.2], [0.2, 0.75, l * 0.1], '#222428'), // crumpled front
    ],
    extras: (l, w) => [...wheels(w, 0.36, l * 0.18, l * 0.8)],
  }),
  ambulance: model('ambulance', {
    capacity: 6,
    paints: ['#ffffff'],
    body: (l, w) => [
      box([w, 1.8, l], [0, 1.35, l / 2]),
      box([w + 0.04, 0.35, l + 0.02], [0, 1.2, l / 2], '#d62828'),
    ],
    extras: (l, w) => [
      box([w * 0.92, 0.6, 0.06], [0, 1.85, -0.02], GLASS),
      box([w + 0.05, 0.6, 1], [0, 1.85, 0.9], GLASS),
      ...wheels(w, 0.42, l * 0.18, l * 0.82),
    ],
    beacons: (_, w) => [
      box([w * 0.36, 0.28, 0.5], [-w * 0.22, 2.42, 1], '#ff2020'),
      box([w * 0.36, 0.28, 0.5], [w * 0.22, 2.42, 1], '#2060ff'),
    ],
  }),
};

// SC: type narrowing — the stream gives a plain string; the guard narrows it to VehicleKind so the
// registry can be indexed without a cast (Java: checked `instanceof` before a downcast).
export const isVehicleKind = (type: string): type is VehicleKind =>
  (VEHICLE_KINDS as readonly string[]).includes(type);

/** The kind to draw: an unknown type from a future simulator looks like a car. */
export const kindOf = (type: string): VehicleKind => (isVehicleKind(type) ? type : 'car');
