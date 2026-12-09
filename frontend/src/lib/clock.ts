/** Clock times of a run. */

export const startMinutes = (start: string): number => {
  const [hours = '8', mins = '0'] = start.split(':');
  return Number(hours) * 60 + Number(mins);
};

/** "HH:MM" of the clock `seconds` after `start`. */
export function wallClock(start: string, seconds: number): string {
  const total = Math.floor(startMinutes(start) + seconds / 60) % (24 * 60);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(Math.floor(total / 60))}:${pad(total % 60)}`;
}
