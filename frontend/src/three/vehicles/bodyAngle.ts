/**
 * Where a vehicle's body points. SUMO reports the heading of the front bumper; a long vehicle
 * turning a corner is not one straight box, its tail follows the path. The body is drawn along the
 * line from the point one body length back on the path to the front, so a bus turning a tight
 * corner no longer swings its tail across the next lane.
 */

export interface Point {
  readonly x: number;
  readonly y: number;
}

const MIN_STEP_M = 0.4; // trail points are at least this far apart
const MAX_POINTS = 40;
/** Differences below this keep SUMO's own heading (no jitter on straight roads). */
const MIN_TURN_DEG = 2;

/** Add the vehicle's place to its trail (newest last), if it has moved far enough. */
export function extend(trail: Point[], at: Point): void {
  const last = trail[trail.length - 1];
  if (last && Math.hypot(at.x - last.x, at.y - last.y) < MIN_STEP_M) return;
  trail.push({ x: at.x, y: at.y });
  if (trail.length > MAX_POINTS) trail.shift();
}

/** SUMO heading (degrees clockwise from north) of the body, given the vehicle's trail. */
export function bodyAngle(
  trail: readonly Point[],
  front: Point,
  length: number,
  tangent: number,
): number {
  let rear: Point | null = null;
  let walked = 0;
  let from = front;
  for (let i = trail.length - 1; i >= 0; i -= 1) {
    const here = trail[i];
    if (!here) continue;
    const step = Math.hypot(from.x - here.x, from.y - here.y);
    if (walked + step >= length) {
      const k = (length - walked) / (step || 1);
      rear = { x: from.x + (here.x - from.x) * k, y: from.y + (here.y - from.y) * k };
      break;
    }
    walked += step;
    from = here;
  }
  if (!rear) return tangent; // not enough history yet (just appeared)
  const chord = (Math.atan2(front.x - rear.x, front.y - rear.y) * 180) / Math.PI;
  const off = ((((chord - tangent) % 360) + 540) % 360) - 180;
  return Math.abs(off) < MIN_TURN_DEG ? tangent : tangent + off;
}
