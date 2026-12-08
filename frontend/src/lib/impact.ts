/** Percentage change between two measured windows. */
export function percentChange(
  value: number | null | undefined,
  base: number | null | undefined,
): number | null {
  if (value == null || base == null || base === 0) return null;
  return ((value - base) / base) * 100;
}

export const signedPercent = (change: number | null): string =>
  change === null ? '–' : `${change > 0 ? '+' : ''}${change.toFixed(0)}%`;
