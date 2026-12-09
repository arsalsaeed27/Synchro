/** One WebGL canvas with everything in it. Remounted when the quality changes. */
import { Canvas } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';

import type { Geometry, Run } from '@/api/types';
import { startMinutes } from '@/lib/clock';
import { useLive } from '@/live/store';
import { useSampled } from '@/live/useSampled';
import type { CurrentIncident } from '@/live/incidents';

import { overviewPose, signalisedJunctions, type PresetId } from './cameraPresets';
import type { CameraRequest, Interaction } from './cameraRequest';
import { Beacons } from './components/Beacons';
import { CameraRig } from './components/CameraRig';
import { DebugHook } from './components/DebugHook';
import { Environment } from './components/Environment';
import { Furniture } from './components/Furniture';
import { Incidents } from './components/Incidents';
import { Ground, Lighting } from './components/Lighting';
import { Pedestrians } from './components/Pedestrians';
import { Roads } from './components/Roads';
import { Signals } from './components/Signals';
import { Headlights, StreetLamps } from './components/NightLights';
import { Vehicles } from './components/Vehicles';
import { Sites } from './components/Sites';
import { ViewReport, type OnView } from './components/ViewReport';
import { daylight, lighting } from './scene/daylight';
import { nearASite, placeSites } from './scene/sites';
import { weatherAreas } from './scene/weather';
import { WeatherEffects } from './components/WeatherEffects';
import { createBeacon } from './frameState';
import type { QualitySettings } from './quality';
import { placeEnvironment } from './scene/placement';
import { roadLayout } from './scene/roadLayout';
import { CONTEXT_LOST } from './webgl';
import { RoadHover } from './components/RoadHover';

const simSeconds = (s: ReturnType<typeof useLive.getState>) => Math.floor(s.t);

export interface SceneCamera {
  readonly request: CameraRequest | null;
  readonly preset: PresetId | null;
  readonly interaction: Interaction;
  readonly restored: (preset: PresetId | null) => void;
  readonly history: (canGoBack: boolean) => void;
}

interface Props {
  readonly geometry: Geometry;
  readonly incidents: readonly CurrentIncident[];
  readonly settings: QualitySettings;
  readonly camera: SceneCamera;
  readonly onUnavailable: (reason: string) => void;
  readonly onHover: (edge: string | null) => void;
  readonly startTime: string;
  readonly weather: Run['weather_periods'];
  readonly onView?: OnView | undefined;
}

export function Scene({
  geometry,
  incidents,
  settings,
  camera,
  onUnavailable,
  onHover,
  startTime,
  weather,
  onView,
}: Props) {
  // SC: immutability — scene data is computed once per network and never changed
  const layout = useMemo(() => roadLayout(geometry), [geometry]);
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const start = useMemo(() => overviewPose(geometry), [geometry]);
  const sites = useMemo(() => placeSites(geometry), [geometry]);
  const city = useMemo(() => {
    const all = placeEnvironment(geometry, { density: settings.density });
    // offices and schools take the plots in front of them
    return {
      ...all,
      buildings: all.buildings.filter((b) => !nearASite(sites, b.centre)),
      trees: all.trees.filter((t) => !nearASite(sites, t.at)),
    };
  }, [geometry, settings.density, sites]);
  const ambulance = useMemo(createBeacon, []);
  const junctionCentres = useMemo(() => junctions.map((j) => j.centre), [junctions]);
  const seconds = useSampled(simSeconds, 500);
  const light = daylight(startMinutes(startTime) + seconds / 60);

  // the renderer drops its context on purpose when it is removed: stop listening before that
  const detach = useRef<() => void>(() => undefined);
  useEffect(() => () => detach.current(), []);

  return (
    <Canvas
      shadows={settings.shadows ? 'soft' : false}
      dpr={[1, settings.maxPixelRatio]}
      camera={{ fov: 42, near: 1, far: 12000, position: start.position }}
      gl={{ antialias: settings.detail, powerPreference: 'high-performance' }}
      onCreated={({ gl }) => {
        const lost = (event: Event) => {
          event.preventDefault();
          onUnavailable(CONTEXT_LOST);
        };
        gl.domElement.addEventListener('webglcontextlost', lost);
        detach.current = () => {
          gl.domElement.removeEventListener('webglcontextlost', lost);
        };
      }}
    >
      <Lighting shadows={settings.shadows} light={light} />
      <Ground bounds={geometry.bounds} light={light} />
      <StreetLamps lamps={city.lamps} level={lighting(light).lamps} junctions={junctionCentres} />
      <Headlights level={lighting(light).lamps} />
      <Roads layout={layout} />
      <RoadHover geometry={geometry} onHover={onHover} />
      <Furniture layout={layout} junctions={junctions} />
      <Environment
        city={city}
        detail={settings.detail}
        shadows={settings.shadows}
        night={lighting(light).night}
      />
      <Vehicles detail={settings.detail} shadows={settings.shadows} ambulance={ambulance} />
      <Pedestrians geometry={geometry} />
      <Sites sites={sites} />
      {onView && <ViewReport onView={onView} />}
      <Signals geometry={geometry} />
      <Incidents geometry={geometry} incidents={incidents} ambulance={ambulance} />
      <Beacons geometry={geometry} incidents={incidents} ambulance={ambulance} />
      <WeatherEffects areas={weatherAreas(geometry, weather, seconds)} />
      <CameraRig
        geometry={geometry}
        ambulance={ambulance}
        request={camera.request}
        preset={camera.preset}
        interaction={camera.interaction}
        onRestored={camera.restored}
        onHistory={camera.history}
      />
      <DebugHook />
    </Canvas>
  );
}
