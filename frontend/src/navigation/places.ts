/**
 * The places worth jumping to on a network, found in its geometry. Nothing is listed by network
 * name: a feature appears only if the geometry contains it.
 */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';
import { signalisedJunctions } from '@/three/cameraPresets';
import { dot, frameAt, mean, sub, unit } from '@/three/scene/planar';
import { opposite, roadModel, type RoadLane, type RoadModel } from '@/three/scene/roadModel';

export type PlaceKind =
  | 'overview'
  | 'junction'
  | 'school'
  | 'crossing'
  | 'stop'
  | 'service'
  | 'oneway'
  | 'uturn'
  | 'median';

export interface Place {
  readonly id: string;
  readonly kind: PlaceKind;
  readonly label: string;
  /** SUMO coordinates. */
  readonly centre: XY;
  /** Direction of the road there, for the viewing angle. */
  readonly direction: XY;
  /** Metres around the centre that should be in view. */
  readonly radius: number;
}

const EAST: XY = [1, 0];

const place = (
  kind: PlaceKind,
  key: string,
  label: string,
  centre: XY,
  radius: number,
  direction: XY = EAST,
): Place => ({ id: `${kind}:${key}`, kind, label, centre, direction, radius });

/** The middle of a lane and its direction there. */
const middle = (lane: RoadLane) => frameAt(lane.line, lane.length / 2);

const longest = (lanes: readonly RoadLane[]): RoadLane | undefined =>
  [...lanes].sort((a, b) => b.length - a.length)[0];

/**
 * A median opening: an unsignalised junction where both directions of one divided road arrive
 * AND leave (a dead end or a plain bend has only one of each).
 */
function medianOpenings(model: RoadModel): XY[] {
  return model.junctions.flatMap((junction) => {
    if (junction.tlsId !== null || junction.shape.length < 3) return [];
    const xs = junction.shape.map((p) => p[0]);
    const ys = junction.shape.map((p) => p[1]);
    const inside = (p: XY | undefined): boolean =>
      p !== undefined &&
      p[0] >= Math.min(...xs) - 1 &&
      p[0] <= Math.max(...xs) + 1 &&
      p[1] >= Math.min(...ys) - 1 &&
      p[1] <= Math.max(...ys) + 1;
    const heading = (a: XY | undefined, b: XY | undefined): XY =>
      unit(sub(b ?? [0, 0], a ?? [0, 0]));
    const arriving = model.carLanes
      .filter((l) => inside(l.line.at(-1)))
      .map((l) => heading(l.line.at(-2), l.line.at(-1)));
    const leaving = model.carLanes
      .filter((l) => inside(l.line[0]))
      .map((l) => heading(l.line[0], l.line[1]));
    const axis = arriving[0];
    if (!axis) return [];
    const both = (list: readonly XY[]) =>
      list.some((d) => dot(d, axis) > 0.9) && list.some((d) => dot(d, axis) < -0.9);
    const straight = [...arriving, ...leaving].every((d) => Math.abs(dot(d, axis)) > 0.9);
    return straight && both(arriving) && both(leaving) ? [mean(junction.shape)] : [];
  });
}

export function buildPlaces(geometry: Geometry): Place[] {
  const model = roadModel(geometry);
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = geometry.bounds;
  const places: Place[] = [
    place(
      'overview',
      'all',
      'Whole network',
      [(minX + maxX) / 2, (minY + maxY) / 2],
      (maxX - minX) / 2,
    ),
  ];
  for (const junction of signalisedJunctions(geometry)) {
    places.push(place('junction', junction.id, junction.name, junction.centre, 28));
  }

  const school = longest(model.carLanes.filter((l) => l.school));
  if (school) {
    const { point, direction } = middle(school);
    // wide enough that the junction the zone leads to is in the picture
    const radius = Math.min(140, school.length * 0.55);
    places.push(place('school', 'zone', 'School zone', point, radius, direction));
  }

  geometry.crossings.forEach((crossing, i) => {
    const ends = crossing.shape.map(xy);
    places.push(place('crossing', String(i), 'Pedestrian crossing', mean(ends), 20));
  });

  const byId = new Map(model.lanes.map((l) => [l.id, l]));
  for (const stop of geometry.bus_stops) {
    const lane = byId.get(stop.lane);
    if (!lane) continue;
    const { point, direction } = frameAt(lane.line, (stop.start + stop.end) / 2);
    places.push(place('stop', stop.id, stop.name ?? 'Wagon stop', point, 25, direction));
  }

  const name = (edge: string) => geometry.lanes.find((l) => l.edge === edge)?.name ?? edge;
  for (const [edge, lanes] of model.edges) {
    const lane = lanes[0];
    if (!lane) continue;
    const service = /service/i.test(name(edge));
    if (!service && !lane.oneWay) continue;
    const { point, direction } = middle(lane);
    // a street already called "One-way ..." needs no prefix
    const road = name(edge);
    const label = service || /one.?way/i.test(road) ? road : `One-way: ${road}`;
    const radius = Math.min(110, lane.length / 2);
    places.push(place(service ? 'service' : 'oneway', edge, label, point, radius, direction));
  }

  medianOpenings(model).forEach((centre, i) => {
    places.push(place('uturn', String(i), 'U-turn slot', centre, 30));
  });

  const divided = [...model.edges.values()].flatMap((lanes) => {
    const inner = lanes.at(-1);
    const facing = inner ? opposite(model, inner) : null;
    return inner && facing && facing.gap >= 0.5 ? [inner] : [];
  });
  const median = longest(divided);
  if (median) {
    const { point, direction } = middle(median);
    places.push(place('median', 'central', 'Central median', point, 40, direction));
  }
  return places;
}
