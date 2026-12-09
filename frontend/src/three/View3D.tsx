/** The 3D live view: same props and same live store as the 2D view. */
import { useMemo, useRef, useState } from 'react';

import { RoadCard } from '@/components/RoadCard';
import { roadNames } from '@/map/roadName';
import { NavigationToolbar } from '@/navigation/NavigationToolbar';
import { buildPlaces } from '@/navigation/places';
import type { ViewProps } from '@/map/viewModes';

import { Controls } from './Controls';
import { FullscreenButton } from './Fullscreen';
import { ClockPill } from './ClockPill';
import { SurgeNotice } from './SurgeNotice';
import { useFullscreen } from './useFullscreen';
import { QUALITY, loadQuality, saveQuality, type Quality } from './quality';
import { Scene } from './Scene';
import { useNavigationCamera } from './useNavigationCamera';

export default function View3D(props: ViewProps) {
  const { geometry, incidents, incidentsReady, onUnavailable, startTime, weather } = props;
  const [quality, setQuality] = useState(() => loadQuality());
  const [hovered, setHovered] = useState<string | null>(null);
  const names = useMemo(() => roadNames(geometry), [geometry]);
  const frame = useRef<HTMLDivElement>(null);
  const fullscreen = useFullscreen(frame);
  const places = useMemo(() => buildPlaces(geometry), [geometry]);
  const camera = useNavigationCamera(geometry, incidents, incidentsReady);

  const chooseQuality = (next: Quality) => {
    saveQuality(next);
    setQuality(next);
  };

  return (
    // the whole block goes full screen, so the camera buttons come along
    <div ref={frame} className={fullscreen.full ? 'flex h-full flex-col bg-bg p-2' : undefined}>
      {/* the page's zoom and places buttons are not on screen then */}
      {fullscreen.full && <NavigationToolbar places={places} showAutoFocus />}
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
        className={`relative overflow-hidden rounded-lg border border-border ${
          fullscreen.full ? 'min-h-0 flex-1' : 'h-[640px]'
        }`}
      >
        <Scene
          key={quality}
          geometry={geometry}
          incidents={incidents}
          settings={QUALITY[quality]}
          camera={camera}
          onUnavailable={onUnavailable}
          onHover={setHovered}
          startTime={startTime}
          weather={weather}
          onView={props.onView}
        />
        <FullscreenButton {...fullscreen} />
        <SurgeNotice incidents={incidents} names={names} />
        <ClockPill startTime={startTime} />
        <RoadCard text={hovered ? (names.get(hovered) ?? null) : null} />
      </div>
    </div>
  );
}
