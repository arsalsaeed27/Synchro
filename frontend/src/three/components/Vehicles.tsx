/** Every vehicle, instanced by type, driven by the same live store as the 2D view. */
import { useFrame } from '@react-three/fiber';
import { useRef } from 'react';
import type { PointLight, Group, Mesh } from 'three';

import { useLive } from '@/live/store';
import { blendAt, poseInto, type MutablePose } from '@/map/interpolate';

import type { Beacon } from '../frameState';
import { useDisposable } from '../resources';
import { FleetMeshes } from '../vehicles/FleetMeshes';
import { VEHICLES, VEHICLE_KINDS, kindOf, type VehicleKind } from '../vehicles/registry';

import { VEHICLE_SIZE } from '@/map/palette';
import { bodyAngle, extend, type Point } from '../vehicles/bodyAngle';
import { Smoke, type SmokeHandle } from './Smoke';

const STOPPED_MPS = 0.5;
const FLASH_MS = 180;

interface Props {
  readonly detail: boolean;
  readonly shadows: boolean;
  /** Written here: where the (first) ambulance is. */
  readonly ambulance: Beacon;
}

/** A few degrees (more would swing into the next lane), decided by the vehicle id so it does not change from frame to frame. */
const CRASH_SKEW = 6;

const crookedness = (id: string): number =>
  Number(id.slice(id.lastIndexOf('.') + 1)) % 2 ? CRASH_SKEW : -CRASH_SKEW;

export function Vehicles({ detail, shadows, ambulance }: Props) {
  const fleets = useDisposable(
    () => VEHICLE_KINDS.map((kind) => new FleetMeshes(VEHICLES[kind], detail, shadows)),
    [detail, shadows],
  );
  const smoke = useRef<SmokeHandle>(null);
  const siren = useRef<Group>(null);
  const light = useRef<PointLight>(null);
  const ring = useRef<Mesh>(null);
  const pose = useRef<MutablePose>({ x: 0, y: 0, angle: 0 });
  const trails = useRef(new Map<string, Point[]>());
  /** The heading to draw: along the path the vehicle really took (see bodyAngle). */
  const along = (id: string, type: string, at: MutablePose): number => {
    const trail = trails.current.get(id) ?? [];
    trails.current.set(id, trail);
    extend(trail, at);
    return bodyAngle(trail, at, VEHICLE_SIZE[type]?.[0] ?? 4.3, at.angle);
  };

  useFrame((_, delta) => {
    const { previous, current } = useLive.getState();
    const dt = Math.min(0.1, delta);
    const now = performance.now();
    for (const item of fleets) item.fleet.begin();
    ambulance.present = false;
    if (trails.current.size > 4 * (current?.snapshot.vehicles.length ?? 0) + 64) {
      const alive = new Set(current?.snapshot.vehicles.map((v) => v.id));
      for (const id of trails.current.keys()) if (!alive.has(id)) trails.current.delete(id);
    }
    smoke.current?.begin();
    if (current) {
      const blend = blendAt(previous, current, now);
      const out = pose.current;
      for (const vehicle of current.snapshot.vehicles) {
        if (vehicle.type === 'works') continue; // cones and a barrier stand there instead
        const kind: VehicleKind = kindOf(vehicle.type);
        poseInto(out, vehicle, blend);
        out.angle = along(vehicle.id, vehicle.type, out);
        // crashed vehicles sit askew, each one the other way (SUMO keeps them in line)
        if (kind === 'wreck') out.angle += crookedness(vehicle.id);
        if (kind === 'breakdown' || kind === 'wreck') smoke.current?.add(out.x, -out.y);
        const meshes = fleets[VEHICLE_KINDS.indexOf(kind)];
        // scene z is minus SUMO y (coords.toScene)
        meshes?.fleet.place(
          vehicle.id,
          out.x,
          -out.y,
          out.angle,
          vehicle.braking || vehicle.speed < STOPPED_MPS,
          dt,
        );
        if (kind === 'ambulance' && !ambulance.present) {
          ambulance.present = true;
          ambulance.x = out.x;
          ambulance.z = -out.y;
          ambulance.angle = out.angle;
        }
      }
    }
    smoke.current?.end(now);
    const red = Math.floor(now / FLASH_MS) % 2 === 0;
    for (const item of fleets) {
      item.fleet.end(dt);
      item.commit();
      item.beacons[0]?.color.setHex(red ? 0xff2020 : 0x3a0505);
      item.beacons[1]?.color.setHex(red ? 0x05103a : 0x2f6bff);
    }
    // one light and one ring, always mounted (adding lights would recompile every shader)
    if (siren.current) {
      siren.current.visible = ambulance.present;
      siren.current.position.set(ambulance.x, 0, ambulance.z);
    }
    if (light.current) {
      light.current.intensity = ambulance.present ? 260 : 0;
      light.current.color.setHex(red ? 0xff3030 : 0x3070ff);
    }
    ring.current?.scale.setScalar(1 + 0.15 * Math.sin(now / 140));
  });

  return (
    <group>
      <Smoke ref={smoke} />
      {fleets.flatMap((item, i) =>
        item.meshes.map((mesh, j) => <primitive key={`${i}-${j}-${mesh.uuid}`} object={mesh} />),
      )}
      <group ref={siren} visible={false}>
        <pointLight ref={light} position={[0, 4, 0]} distance={40} intensity={0} />
        <mesh ref={ring} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.2, 0]}>
          <ringGeometry args={[5.5, 6.6, 40]} />
          <meshBasicMaterial color="#ff4040" transparent opacity={0.75} />
        </mesh>
      </group>
    </group>
  );
}
