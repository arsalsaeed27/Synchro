/**
 * Lights of the night: street lamps with a pool of light on the road, and the headlights, beams
 * and taillights of vehicles. All are glow sprites (points and flat discs): cheap, no real lights.
 * They come on gradually at dusk: `level` runs from 0 to 1, and each lamp has its own threshold.
 */
import { useFrame } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef } from 'react';
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  CircleGeometry,
  Color,
  Euler,
  Matrix4,
  MeshBasicMaterial,
  PointsMaterial,
  Quaternion,
  Vector3,
  type InstancedMesh,
} from 'three';

import { useLive } from '@/live/store';
import { VEHICLE_SIZE } from '@/map/palette';

import { toScene } from '../coords';
import { useDisposable } from '../resources';
import type { Lamp } from '../scene/placement';
import { glowTexture } from '../textures';

const MAX_VEHICLES = 800;
const LAMP_HEIGHT = 5.8;
const REACH = 1.35; // the lamp head hangs this far towards the road
const JUNCTION_M = 30;
const FLAT = new Quaternion().setFromEuler(new Euler(-Math.PI / 2, 0, 0)); // lying on the road

export interface NightVehicle {
  readonly x: number;
  readonly y: number;
  readonly angle: number;
  readonly type: string;
  readonly braking: boolean;
}

/** Where the lights are drawn: the live stream, or any other source (the login page's cars). */
export type VehicleSource = () => readonly NightVehicle[];

const liveVehicles: VehicleSource = () => useLive.getState().current?.snapshot.vehicles ?? [];

function pointsOf(count: number, size: number) {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(count * 3), 3));
  geometry.setAttribute('color', new BufferAttribute(new Float32Array(count * 3), 3));
  const map = glowTexture();
  const material = new PointsMaterial({
    map,
    size,
    vertexColors: true,
    transparent: true,
    depthWrite: false,
    blending: AdditiveBlending,
  });
  return [geometry, material, map] as const;
}

/** A lamp's own moment of coming on, spread over the dusk (fixed per lamp). */
const threshold = (i: number): number => ((i * 2654435761) % 1000) / 1000;
const on = (level: number, i: number): number =>
  Math.min(1, Math.max(0, (level - 0.7 * threshold(i)) * 3));

export function StreetLamps({
  lamps,
  level,
  junctions,
}: {
  lamps: readonly Lamp[];
  level: number;
  /** Signalised junction centres (SUMO metres): lamps near one are brighter. */
  junctions: readonly (readonly [number, number])[];
}) {
  const near = useMemo(
    () =>
      lamps.map((l) =>
        junctions.some((j) => Math.hypot(l.at[0] - j[0], l.at[1] - j[1]) < JUNCTION_M),
      ),
    [lamps, junctions],
  );
  const [glow, glowMaterial] = useDisposable(() => {
    const [g, m] = pointsOf(lamps.length, 11);
    const p = g.getAttribute('position');
    lamps.forEach((lamp, i) => {
      const [x, , z] = toScene(...lamp.at);
      const [dx, , dz] = toScene(...lamp.towards);
      p.setXYZ(i, x + dx * REACH, LAMP_HEIGHT, z + dz * REACH);
    });
    return [g, m] as const;
  }, [lamps]);
  const [pool, poolMaterial] = useDisposable(
    () =>
      [
        new CircleGeometry(1, 20),
        new MeshBasicMaterial({
          color: '#ffffff',
          map: glowTexture(),
          transparent: true,
          depthWrite: false,
          blending: AdditiveBlending,
        }),
      ] as const,
    [],
  );
  const pools = useRef<InstancedMesh>(null);

  useLayoutEffect(() => {
    const m = new Matrix4();
    lamps.forEach((lamp, i) => {
      const [x, , z] = toScene(...lamp.at);
      const [dx, , dz] = toScene(...lamp.towards);
      const size = near[i] ? 10 : 7.5; // a bigger pool at junctions
      m.compose(new Vector3(x + dx * 2.2, 0.2, z + dz * 2.2), FLAT, new Vector3(size, size, 1));
      pools.current?.setMatrixAt(i, m);
    });
    if (pools.current) pools.current.instanceMatrix.needsUpdate = true;
  }, [lamps, near]);

  const shown = useRef(-1);
  useFrame(() => {
    if (Math.abs(level - shown.current) < 0.01) return; // nothing changed: nothing to upload
    shown.current = level;
    const colour = glow.getAttribute('color');
    const warm = new Color();
    lamps.forEach((_, i) => {
      const k = on(level, i) * (near[i] ? 1 : 0.75);
      colour.setXYZ(i, 1.0 * k, 0.8 * k, 0.4 * k);
      warm.setRGB(1.0 * k * 0.55, 0.78 * k * 0.55, 0.38 * k * 0.55);
      pools.current?.setColorAt(i, warm);
    });
    colour.needsUpdate = true;
    if (pools.current?.instanceColor) pools.current.instanceColor.needsUpdate = true;
  });

  if (level <= 0.001) return null;
  return (
    <>
      <points geometry={glow} material={glowMaterial} frustumCulled={false} />
      <instancedMesh
        ref={pools}
        args={[pool, poolMaterial, lamps.length]}
        frustumCulled={false}
        renderOrder={2}
      />
    </>
  );
}

export function Headlights({
  level,
  source = liveVehicles,
}: {
  level: number;
  source?: VehicleSource;
}) {
  const [front, frontMaterial] = useDisposable(() => pointsOf(MAX_VEHICLES, 4.2), []);
  const [beam, beamMaterial] = useDisposable(() => pointsOf(MAX_VEHICLES * 2, 6.5), []);
  const [back, backMaterial] = useDisposable(() => pointsOf(MAX_VEHICLES, 3.2), []);
  useFrame(() => {
    if (level <= 0.001) return;
    const vehicles = source();
    const count = Math.min(MAX_VEHICLES, vehicles.length);
    const f = front.getAttribute('position');
    const fc = front.getAttribute('color');
    const b = beam.getAttribute('position');
    const bc = beam.getAttribute('color');
    const t = back.getAttribute('position');
    const tc = back.getAttribute('color');
    for (let i = 0; i < count; i += 1) {
      const v = vehicles[i];
      if (!v) continue;
      const radians = (v.angle * Math.PI) / 180;
      const [sx, sy] = [Math.sin(radians), Math.cos(radians)]; // SUMO heading, y north
      const length = VEHICLE_SIZE[v.type]?.[0] ?? 4.3;
      // the stream reports the middle of the front bumper
      f.setXYZ(i, v.x + sx * 0.3, 0.8, -(v.y + sy * 0.3));
      fc.setXYZ(i, 1 * level, 0.96 * level, 0.78 * level);
      for (const [k, ahead, fade] of [
        [0, 3.5, 0.28],
        [1, 7, 0.16],
      ] as const) {
        b.setXYZ(2 * i + k, v.x + sx * ahead, 0.6, -(v.y + sy * ahead));
        bc.setXYZ(2 * i + k, fade * level, fade * 0.95 * level, fade * 0.7 * level);
      }
      t.setXYZ(i, v.x - sx * (length - 0.2), 0.9, -(v.y - sy * (length - 0.2)));
      const red = (v.braking ? 1 : 0.45) * level; // brighter while braking
      tc.setXYZ(i, red, 0.04 * red, 0.04 * red);
    }
    for (const attribute of [f, fc, b, bc, t, tc]) attribute.needsUpdate = true;
    front.setDrawRange(0, count);
    beam.setDrawRange(0, 2 * count);
    back.setDrawRange(0, count);
  });
  if (level <= 0.001) return null;
  return (
    <>
      <points geometry={front} material={frontMaterial} frustumCulled={false} />
      <points geometry={beam} material={beamMaterial} frustumCulled={false} />
      <points geometry={back} material={backMaterial} frustumCulled={false} />
    </>
  );
}
