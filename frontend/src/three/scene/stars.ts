/** Fixed stars for the night sky. Pure. */

export const RADIUS = 4000;
const STARS = 650;

/** Same stars every time (a small deterministic generator), mostly faint, a few bright. */
export function starField(count = STARS): { positions: number[]; brightness: number[] } {
  let seed = 20261208;
  const next = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 2 ** 32;
  };
  const positions: number[] = [];
  const brightness: number[] = [];
  for (let i = 0; i < count; i += 1) {
    const turn = next() * 2 * Math.PI;
    const height = 0.06 + next() * 0.94; // above the horizon only
    const flat = Math.sqrt(1 - height * height);
    positions.push(Math.cos(turn) * flat * RADIUS, height * RADIUS, Math.sin(turn) * flat * RADIUS);
    brightness.push(next() < 0.06 ? 1 : 0.18 + next() * 0.3); // a few bright ones
  }
  return { positions, brightness };
}
