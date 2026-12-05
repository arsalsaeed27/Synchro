/** Small checked conversions from `unknown`. Each throws `Invalid` naming the bad field. */

export class Invalid extends Error {}

export type Json = Readonly<Record<string, unknown>>;

export function record(value: unknown, name: string): Json {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new Invalid(`${name} is not an object`);
  }
  return value as Json;
}

export function list(value: unknown, name: string): readonly unknown[] {
  if (!Array.isArray(value)) throw new Invalid(`${name} is not an array`);
  return value;
}

export function num(value: unknown, name: string): number {
  // NaN and Infinity are numbers to TypeScript but would break drawing
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Invalid(`${name} is not a finite number`);
  }
  return value;
}

export function str(value: unknown, name: string): string {
  if (typeof value !== 'string') throw new Invalid(`${name} is not a string`);
  return value;
}

export function bool(value: unknown, name: string): boolean {
  if (typeof value !== 'boolean') throw new Invalid(`${name} is not a boolean`);
  return value;
}

// SC: generics — the allowed values define the result type, so no cast is needed at call sites.
export function oneOf<const T extends string>(
  value: unknown,
  allowed: readonly T[],
  name: string,
): T {
  const found = allowed.find((option) => option === value);
  if (found === undefined) throw new Invalid(`${name} is not one of ${allowed.join(', ')}`);
  return found;
}

export function mapValues<T>(
  value: unknown,
  name: string,
  convert: (item: unknown, name: string) => T,
): Record<string, T> {
  return Object.fromEntries(
    Object.entries(record(value, name)).map(([key, item]) => [
      key,
      convert(item, `${name}.${key}`),
    ]),
  );
}
