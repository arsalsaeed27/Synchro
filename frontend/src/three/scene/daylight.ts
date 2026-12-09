/** How light it is at a time of day, and what that does to the scene. Pure. */

const DAWN = [6 * 60, 7 * 60] as const; // night turns into day
const DUSK = [18 * 60, 19 * 60] as const; // day turns into night

/** 1 in daylight, 0 at night, a smooth blend at dawn and dusk. */
export function daylight(minuteOfDay: number): number {
  const m = ((minuteOfDay % 1440) + 1440) % 1440;
  if (m >= DAWN[1] && m < DUSK[0]) return 1;
  if (m >= DAWN[0] && m < DAWN[1]) return (m - DAWN[0]) / (DAWN[1] - DAWN[0]);
  if (m >= DUSK[0] && m < DUSK[1]) return 1 - (m - DUSK[0]) / (DUSK[1] - DUSK[0]);
  return 0;
}

const channel = (hex: string, i: number): number => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16);

/** `night` at 0, `day` at 1, in between linearly. Colours are "#rrggbb". */
export function blend(night: string, day: string, light: number): string {
  const mixed = [0, 1, 2].map((i) =>
    Math.round(channel(night, i) + (channel(day, i) - channel(night, i)) * light)
      .toString(16)
      .padStart(2, '0'),
  );
  return `#${mixed.join('')}`;
}

/** 0 until `from`, 1 from `to` (either way round), smooth in between. */
export function smoothstep(from: number, to: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - from) / (to - from)));
  return t * t * (3 - 2 * t);
}

/** How far the lamps and headlights have come on: 0 by day, 1 at full night, gradual at dusk. */
export const lampLevel = (light: number): number => smoothstep(0.85, 0.25, light);

/** Share of the stars shown: none until it is properly dark. */
export const starLevel = (light: number): number => smoothstep(0.5, 0.05, light);

/** Colours and strengths for a given amount of daylight. */
export function lighting(light: number) {
  const level = (night: number, day: number) => night + (day - night) * light;
  return {
    /** The sky at the horizon, also the colour of the distance haze. */
    sky: blend('#27406f', '#bfd9ef', light),
    zenith: blend('#070d22', '#bfd9ef', light),
    ground: blend('#4a6f55', '#7da35a', light),
    ambient: level(1.35, 1.1),
    ambientSky: blend('#8aa6e6', '#dfefff', light),
    ambientGround: blend('#3b4a66', '#6b7a4a', light),
    /** Sun by day, moon at night: pale blue and weaker, so lamps and headlights stand out. */
    sun: level(0.5, 1.7),
    sunColor: blend('#a9c2ff', '#fff1d6', light),
    lamps: lampLevel(light),
    stars: starLevel(light),
    /** 0 by day, 1 at night: how many windows are lit. */
    night: 1 - light,
    lampsOn: lampLevel(light) > 0.01,
  };
}
