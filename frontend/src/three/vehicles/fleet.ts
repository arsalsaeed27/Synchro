/**
 * Instance slots of one vehicle type. Each vehicle keeps its slot while it is on the road; only
 * slots whose pose changed are rewritten. Pure: it fills a Float32Array of 4x4 matrices and
 * allocates nothing once vehicles have their slots.
 */

const GROW_SEC = 0.25;
const SHRINK_SEC = 0.2;
const MOVED = 0.002;

export class Fleet {
  /** Column-major 4x4 matrices, one per slot; shared with the instanced meshes. */
  // SC: mutability — a buffer rewritten in place every frame, unlike the readonly scene data
  readonly matrices: Float32Array;
  /** Highest slot ever used + 1: how many instances to draw. */
  count = 0;
  /** Range of slots rewritten since `begin` (first > last: none). */
  first = 0;
  last = -1;
  /** Vehicles given a slot, and slots whose braking state changed, since `begin`. */
  readonly assigned: string[] = [];
  readonly toggled: number[] = [];

  private readonly slots = new Map<string, number>();
  private readonly ids: (string | null)[];
  private readonly x: Float32Array;
  private readonly z: Float32Array;
  private readonly angle: Float32Array;
  private readonly size: Float32Array;
  private readonly seen: Uint32Array;
  private readonly braking: Uint8Array;
  private readonly free: number[] = [];
  private frame = 0;

  constructor(readonly capacity: number) {
    this.matrices = new Float32Array(capacity * 16);
    this.ids = new Array<string | null>(capacity).fill(null);
    this.x = new Float32Array(capacity);
    this.z = new Float32Array(capacity);
    this.angle = new Float32Array(capacity);
    this.size = new Float32Array(capacity);
    this.seen = new Uint32Array(capacity);
    this.braking = new Uint8Array(capacity);
  }

  slotOf(id: string): number | undefined {
    return this.slots.get(id);
  }

  isBraking(slot: number): boolean {
    return this.braking[slot] === 1;
  }

  begin(): void {
    this.frame += 1;
    this.first = this.capacity;
    this.last = -1;
    this.assigned.length = 0;
    this.toggled.length = 0;
  }

  /** The vehicle is on the road at scene position (x, z) with this SUMO heading. */
  place(id: string, x: number, z: number, angle: number, braking: boolean, dt: number): void {
    let slot = this.slots.get(id);
    let changed = false;
    if (slot === undefined) {
      slot = this.free.pop() ?? (this.count < this.capacity ? this.count++ : undefined);
      if (slot === undefined) return; // full: this vehicle is not drawn
      this.slots.set(id, slot);
      this.ids[slot] = id;
      this.size[slot] = 0.2; // grows into place instead of popping up
      this.braking[slot] = braking ? 1 : 0;
      this.assigned.push(id);
      changed = true;
    }
    this.seen[slot] = this.frame;
    const size = this.size[slot] ?? 1;
    if (size < 1) {
      this.size[slot] = Math.min(1, size + dt / GROW_SEC);
      changed = true;
    }
    if ((this.braking[slot] === 1) !== braking) {
      this.braking[slot] = braking ? 1 : 0;
      this.toggled.push(slot);
    }
    changed ||=
      Math.abs((this.x[slot] ?? 0) - x) > MOVED ||
      Math.abs((this.z[slot] ?? 0) - z) > MOVED ||
      Math.abs((this.angle[slot] ?? 0) - angle) > MOVED;
    if (!changed) return;
    this.x[slot] = x;
    this.z[slot] = z;
    this.angle[slot] = angle;
    this.write(slot);
  }

  /** Shrink away whatever was not placed this frame, and free its slot. */
  end(dt: number): void {
    for (let slot = 0; slot < this.count; slot += 1) {
      const id = this.ids[slot];
      if (id === null || id === undefined || this.seen[slot] === this.frame) continue;
      this.size[slot] = Math.max(0, (this.size[slot] ?? 0) - dt / SHRINK_SEC);
      this.write(slot);
      if (this.size[slot] === 0) {
        this.slots.delete(id);
        this.ids[slot] = null;
        this.free.push(slot);
      }
    }
  }

  /** Rotation about the up axis (by -angle), uniform scale and translation, in place. */
  private write(slot: number): void {
    const s = this.size[slot] ?? 0;
    const turn = (-(this.angle[slot] ?? 0) * Math.PI) / 180;
    const c = Math.cos(turn) * s;
    const n = Math.sin(turn) * s;
    const m = this.matrices;
    const o = slot * 16;
    m[o] = c;
    m[o + 2] = -n;
    m[o + 5] = s;
    m[o + 8] = n;
    m[o + 10] = c;
    m[o + 12] = this.x[slot] ?? 0;
    m[o + 14] = this.z[slot] ?? 0;
    m[o + 15] = 1;
    this.first = Math.min(this.first, slot);
    this.last = Math.max(this.last, slot);
  }
}

/** A stable paint index for a vehicle id, so its colour never changes. */
export function paintIndex(id: string, paints: number): number {
  let hash = 0;
  for (let i = 0; i < id.length; i += 1) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return hash % paints;
}
