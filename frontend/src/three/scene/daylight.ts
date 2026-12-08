/** How light it is at a time of day, for the 3D view. */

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

export function lighting(light: number) {
  const level = (night: number, day: number) => night + (day - night) * light;
  return {
    sky: blend('#0b1226', '#bfd9ef', light),
    ground: blend('#233320', '#7da35a', light),
    ambient: level(0.75, 1.1),
    sun: level(0.3, 1.7),
    lampsOn: light < 0.75,
  };
}
