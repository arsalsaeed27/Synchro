import { VEHICLE_SIZE } from '@/map/palette';
import { Fleet, paintIndex } from '@/three/vehicles/fleet';
import {
  VEHICLES,
  VEHICLE_KINDS,
  isVehicleKind,
  kindOf,
  type VehicleModel,
} from '@/three/vehicles/registry';

describe('vehicle registry', () => {
  it('has a model for every vehicle type the simulator sends', () => {
    for (const type of Object.keys(VEHICLE_SIZE)) expect(isVehicleKind(type)).toBe(true);
    expect(Object.keys(VEHICLES).sort()).toEqual([...VEHICLE_KINDS].sort());
  });

  it('narrows a string and draws an unknown type as a car', () => {
    expect(isVehicleKind('bus')).toBe(true);
    expect(isVehicleKind('toString')).toBe(false);
    expect(kindOf('hovercraft')).toBe('car');
    expect(kindOf('truck')).toBe('truck');
  });

  it.each(VEHICLE_KINDS)('%s answers the same interface with its own shape', (kind) => {
    const model: VehicleModel = VEHICLES[kind];
    const low = model.parts(false);
    const high = model.parts(true);
    expect(low.length).toBeGreaterThan(0);
    expect(high.length).toBeGreaterThan(low.length);
    expect(model.rearLights).toHaveLength(2);
    // the position is the front bumper: the body lies behind it and no longer than the vehicle
    for (const part of high) {
      const half = part.shape === 'box' ? part.size[2] / 2 : part.size[0];
      expect(part.at[2] - half).toBeGreaterThanOrEqual(-0.1);
      expect(part.at[2] + half).toBeLessThanOrEqual(model.length + 0.1);
    }
  });

  it('gives flashing lights to the ambulance alone', () => {
    expect(VEHICLE_KINDS.filter((k) => VEHICLES[k].beacons)).toEqual(['ambulance']);
  });
});

const step = 1; // seconds: long enough to finish growing or shrinking at once

function frame(fleet: Fleet, vehicles: readonly [string, number, number, boolean?][]): void {
  fleet.begin();
  for (const [id, x, angle, braking] of vehicles) {
    fleet.place(id, x, 0, angle, braking ?? false, step);
  }
  fleet.end(step);
}

const at = (fleet: Fleet, id: string) => {
  const o = (fleet.slotOf(id) ?? -1) * 16;
  return { x: fleet.matrices[o + 12], size: fleet.matrices[o + 5] };
};

describe('fleet slots', () => {
  it('keeps a slot per vehicle and rewrites only what moved', () => {
    const fleet = new Fleet(4);
    frame(fleet, [
      ['a', 1, 0],
      ['b', 2, 0],
    ]);
    expect(fleet).toMatchObject({ count: 2, first: 0, last: 1, assigned: ['a', 'b'] });
    frame(fleet, [
      ['a', 1, 0],
      ['b', 3, 0],
    ]);
    expect(fleet).toMatchObject({ first: 1, last: 1, assigned: [] });
    expect(at(fleet, 'b').x).toBe(3);
    frame(fleet, [
      ['a', 1, 0],
      ['b', 3, 0],
    ]);
    expect(fleet.last).toBe(-1); // nothing to upload (a paused run)
  });

  it('grows a new vehicle and shrinks a leaving one instead of popping', () => {
    const fleet = new Fleet(4);
    fleet.begin();
    fleet.place('a', 5, 0, 0, false, 0.05);
    fleet.end(0.05);
    const small = at(fleet, 'a').size ?? 1;
    expect(small).toBeGreaterThan(0);
    expect(small).toBeLessThan(1);
    frame(fleet, [['a', 5, 0]]);
    expect(at(fleet, 'a').size).toBe(1);

    fleet.begin();
    fleet.end(0.1);
    expect(at(fleet, 'a').size).toBeCloseTo(0.5);
    fleet.begin();
    fleet.end(0.2);
    expect(fleet.slotOf('a')).toBeUndefined();
    frame(fleet, [['c', 7, 0]]);
    expect(fleet).toMatchObject({ count: 1 }); // the freed slot is used again
  });

  it('turns the model by the SUMO angle', () => {
    const fleet = new Fleet(1);
    frame(fleet, [['a', 0, 90]]); // east
    // the model's nose (0, 0, -1) must land on +x: that is minus the third column
    expect(-(fleet.matrices[8] ?? 0)).toBeCloseTo(1);
    expect(-(fleet.matrices[10] ?? 0)).toBeCloseTo(0);
  });

  it('reports braking changes and ignores vehicles beyond its capacity', () => {
    const fleet = new Fleet(1);
    frame(fleet, [
      ['a', 0, 0],
      ['b', 1, 0],
    ]);
    expect(fleet.slotOf('b')).toBeUndefined();
    frame(fleet, [['a', 0, 0, true]]);
    expect(fleet.toggled).toEqual([0]);
    expect(fleet.isBraking(0)).toBe(true);
  });

  it('paints a vehicle the same way every time', () => {
    expect(paintIndex('veh00012', 6)).toBe(paintIndex('veh00012', 6));
    expect(paintIndex('veh00012', 6)).toBeLessThan(6);
  });
});
