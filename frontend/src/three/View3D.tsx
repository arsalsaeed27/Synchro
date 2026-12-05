/** The 3D live view: same props and same live store as the 2D view. */
import { useMemo, useState } from 'react';

import { useSampled } from '@/live/useSampled';
import type { useLive } from '@/live/store';
import type { ViewProps } from '@/map/viewModes';

import { nextJunction, resolvePreset, signalisedJunctions, type PresetId } from './cameraPresets';
import { Controls } from './Controls';
import { Hud } from './Hud';
import { QUALITY, loadQuality, saveQuality, type Quality } from './quality';
import { Scene, type CameraRequest } from './Scene';

const ambulanceNow = (s: ReturnType<typeof useLive.getState>) =>
  s.current?.snapshot.vehicles.some((v) => v.type === 'ambulance') ?? false;

export default function View3D({ geometry, incidents, onUnavailable }: ViewProps) {
  const [quality, setQuality] = useState(() => loadQuality());
  const [camera, setCamera] = useState<CameraRequest>({
    preset: 'overview',
    junction: 0,
    request: 0,
  });
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const hasAmbulance = useSampled(ambulanceNow, 300);
  // following stops by itself when the ambulance leaves
  const preset = resolvePreset(camera.preset, hasAmbulance);

  const choosePreset = (next: PresetId) => {
    setCamera((c) => ({
      preset: next,
      junction:
        next === 'junction' && c.preset === 'junction'
          ? nextJunction(c.junction, junctions.length)
          : c.junction,
      request: c.request + 1,
    }));
  };
  const chooseQuality = (next: Quality) => {
    saveQuality(next);
    setQuality(next);
  };

  return (
    <div>
      <Controls
        preset={preset}
        junctionName={junctions[camera.junction]?.name}
        hasAmbulance={hasAmbulance}
        quality={quality}
        onPreset={choosePreset}
        onQuality={chooseQuality}
      />
      <div
        data-view="3d"
        className="relative h-[640px] overflow-hidden rounded-lg border border-border"
      >
        <Scene
          key={quality}
          geometry={geometry}
          incidents={incidents}
          settings={QUALITY[quality]}
          camera={{ ...camera, preset }}
          onUnavailable={onUnavailable}
        />
        <Hud geometry={geometry} incidents={incidents} />
      </div>
    </div>
  );
}
