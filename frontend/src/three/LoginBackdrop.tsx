/**
 * The town behind the login card: the 3D view's own scenery from a slowly panning camera, with decorative
 * traffic at road speed. No login exists yet, so nothing here is a simulation or comes from the
 * server; there are no figures on screen.
 */
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';

import type { Geometry } from '@/api/types';
import town from '@/data/login-town.json';

import { signalisedJunctions } from './cameraPresets';
import { toScene } from './coords';
import { Environment } from './components/Environment';
import { Furniture } from './components/Furniture';
import { Ground, Lighting } from './components/Lighting';
import { Roads } from './components/Roads';
import { Signals } from './components/Signals';
import { cameraAt, prefersReducedMotion } from './loginCamera';
import { QUALITY } from './quality';
import { useDisposable } from './resources';
import { placeEnvironment } from './scene/placement';
import { roadLayout } from './scene/roadLayout';
import { FleetMeshes } from './vehicles/FleetMeshes';
import { VEHICLES } from './vehicles/registry';
import { advance, drivingRoutes, initialCars, poseOnRoute, signalsAt } from './loginTraffic';

// a copy of sumo/networks/synchro_town/geometry.json
const GEOMETRY = town as unknown as Geometry;
const SETTINGS = QUALITY.high;
const KINDS = ['car', 'rickshaw', 'car', 'motorcycle', 'car', 'wagon'] as const;
const FLEETS = ['car', 'rickshaw', 'motorcycle', 'wagon'] as const;
/** Camera seen from the junction: metres east, up and south. A street-corner view. */
const OFFSET = [-38, 40, 44] as const;
/** The camera looks this far to the right of the junction, leaving room for the card. */
const ASIDE = 13;

// seconds since the page opened, shared by the cars and the lamps
const clock = { seconds: 0 };
const readSignals = () => signalsAt(GEOMETRY, clock.seconds);

/** Slides the camera along its pan; its direction was set once and is left alone. */
function Pan({
  home,
  right,
}: {
  home: [number, number, number];
  right: readonly [number, number];
}) {
  const elapsed = useRef(0);
  useFrame(({ camera }, delta) => {
    elapsed.current += Math.min(0.1, delta);
    camera.position.set(...cameraAt(home, right, elapsed.current, false));
  });
  return null;
}

/** The still picture is drawn again once the sun is in place; the first frame is too early. */
function Settle() {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    const timers = [100, 500].map((ms) =>
      window.setTimeout(() => {
        invalidate();
      }, ms),
    );
    return () => {
      timers.forEach((timer) => {
        window.clearTimeout(timer);
      });
    };
  }, [invalidate]);
  return null;
}

function Traffic({ still }: { still: boolean }) {
  const routes = useMemo(() => drivingRoutes(GEOMETRY), []);
  const cars = useMemo(() => routes.map((r, i) => initialCars(r, i * 100)), [routes]);
  const fleets = useDisposable(
    () => FLEETS.map((kind) => new FleetMeshes(VEHICLES[kind], SETTINGS.detail, SETTINGS.shadows)),
    [],
  );
  useFrame((_, delta) => {
    const dt = Math.min(0.1, delta);
    clock.seconds += dt;
    for (const item of fleets) item.fleet.begin();
    advance(routes, cars, clock.seconds, dt);
    routes.forEach((route, r) => {
      (cars[r] ?? []).forEach((car) => {
        const pose = poseOnRoute(route, car.distance);
        const kind = FLEETS.indexOf(KINDS[car.key % KINDS.length] ?? 'car');
        // scene z is minus SUMO y; a new id each lap, so a car does not slide back to the start
        fleets[kind]?.fleet.place(
          `${car.key}.${car.lap}`,
          pose.x,
          -pose.y,
          pose.angle,
          false,
          still ? 1 : dt,
        ); // 1 s: full size
      });
    });
    for (const item of fleets) {
      item.fleet.end(dt);
      item.commit();
    }
  });
  return (
    <>
      {fleets.flatMap((item, i) =>
        item.meshes.map((mesh, j) => <primitive key={`${i}-${j}-${mesh.uuid}`} object={mesh} />),
      )}
    </>
  );
}

export default function LoginBackdrop() {
  const still = useMemo(prefersReducedMotion, []);
  const layout = useMemo(() => roadLayout(GEOMETRY), []);
  const junctions = useMemo(() => signalisedJunctions(GEOMETRY), []);
  const city = useMemo(() => placeEnvironment(GEOMETRY, { density: SETTINGS.density }), []);
  const camera = useMemo(() => {
    const junction = junctions.find((j) => j.id === 'J2');
    const [x, , z] = toScene(...(junction?.centre ?? [0, 0]));
    const [east, up, south] = OFFSET;
    const flat = Math.hypot(east, south);
    // unit vector pointing to the right of the screen, on the ground
    const right = [south / flat, -east / flat] as const;
    const target: [number, number, number] = [x + right[0] * ASIDE, 0, z + right[1] * ASIDE];
    const position: [number, number, number] = [target[0] + east, up, target[2] + south];
    return { position, target, right };
  }, [junctions]);
  return (
    <Canvas
      aria-hidden="true"
      // reduced motion: draw the scene once and leave it
      frameloop={still ? 'demand' : 'always'}
      shadows="soft"
      dpr={[1, 1.5]}
      camera={{ fov: 42, near: 1, far: 12000, position: camera.position }}
      onCreated={({ camera: view }) => {
        view.lookAt(...camera.target);
      }}
    >
      <Lighting shadows={SETTINGS.shadows} />
      <Ground bounds={GEOMETRY.bounds} />
      <Roads layout={layout} />
      <Furniture layout={layout} junctions={junctions} labels={false} />
      <Environment city={city} detail={SETTINGS.detail} shadows={SETTINGS.shadows} labels={false} />
      <Signals geometry={GEOMETRY} read={readSignals} />
      <Traffic still={still} />
      {still && <Settle />}
      {!still && <Pan home={camera.position} right={camera.right} />}
    </Canvas>
  );
}
