/** The 3D live view: same props and same live store as the 2D view. */
import { useState } from 'react';

import type { ViewProps } from '@/map/viewModes';

import { Controls } from './Controls';
import { Hud } from './Hud';
import { QUALITY, loadQuality, saveQuality, type Quality } from './quality';
import { Scene } from './Scene';
import { useNavigationCamera } from './useNavigationCamera';

export default function View3D({ geometry, incidents, incidentsReady, onUnavailable }: ViewProps) {
  const [quality, setQuality] = useState(() => loadQuality());
  const camera = useNavigationCamera(geometry, incidents, incidentsReady);

  const chooseQuality = (next: Quality) => {
    saveQuality(next);
    setQuality(next);
  };

  return (
    <div>
      <Controls
        preset={camera.preset}
        junctionName={camera.junctionName}
        hasAmbulance={camera.hasAmbulance}
        quality={quality}
        onPreset={camera.choosePreset}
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
          camera={camera}
          onUnavailable={onUnavailable}
        />
        <Hud geometry={geometry} incidents={incidents} />
      </div>
    </div>
  );
}
