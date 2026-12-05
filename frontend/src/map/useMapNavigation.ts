/**
 * The 2D camera: obeys the navigation requests with a short animated move and remembers where the
 * user was. Any manual input takes the camera back at once.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import { useLive } from '@/live/store';
import { ambulanceIn } from '@/navigation/ambulance';
import { locateIncident } from '@/navigation/incidentLocation';
import { useNavigation, type NavTarget } from '@/navigation/store';
import { mapCamera, viewMemory, zoomed, type MapCamera } from '@/navigation/viewpoint';

import { fit, type XY } from './geometry';

const MOVE_MS = 600;
export const HIGHLIGHT_MS = 2500;
const ease = (t: number): number => 1 - (1 - t) ** 3;

export interface Highlight {
  readonly centre: XY;
  readonly until: number;
}

interface Size {
  readonly width: number;
  readonly height: number;
}

export function useMapNavigation(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
  area: Size,
) {
  const [camera, setCamera] = useState<MapCamera>(() =>
    fit(geometry.bounds, area.width, area.height, 48),
  );
  const command = useNavigation((s) => s.command);
  const highlight = useRef<Highlight | null>(null);
  const memory = useRef(viewMemory<MapCamera>());
  const frame = useRef(0);
  const following = useRef(false);
  const latest = useRef({ camera, area, incidents });
  latest.current = { camera, area, incidents };

  /** Stop any automatic movement: the user is in charge. */
  const release = useCallback(() => {
    cancelAnimationFrame(frame.current);
    following.current = false;
  }, []);

  const animate = useCallback(
    (to: MapCamera) => {
      release();
      const from = latest.current.camera;
      const start = performance.now();
      const tick = (now: number) => {
        const t = Math.min(1, (now - start) / MOVE_MS);
        const k = ease(t);
        setCamera({
          scale: from.scale + (to.scale - from.scale) * k,
          x: from.x + (to.x - from.x) * k,
          y: from.y + (to.y - from.y) * k,
        });
        if (t < 1) frame.current = requestAnimationFrame(tick);
      };
      frame.current = requestAnimationFrame(tick);
    },
    [release],
  );

  const obey = useCallback(
    (target: NavTarget) => {
      const { width, height } = latest.current.area;
      const jump = (to: MapCamera) => {
        memory.current.remember(latest.current.camera);
        animate(to);
        useNavigation.getState().setCanGoBack(true);
      };
      const mark = (centre: XY) => {
        highlight.current = { centre, until: performance.now() + HIGHLIGHT_MS };
      };
      switch (target.kind) {
        case 'zoom':
          release();
          setCamera((c) => zoomed(c, 1 / target.factor, width, height));
          break;
        case 'back': {
          const previous = memory.current.restore();
          if (previous) animate(previous);
          useNavigation.getState().setCanGoBack(false);
          break;
        }
        case 'place': {
          const { place } = target;
          jump(
            place.kind === 'overview'
              ? fit(geometry.bounds, width, height, 48)
              : mapCamera(geometry.bounds, place, width, height),
          );
          if (place.kind !== 'overview') mark(place.centre);
          break;
        }
        case 'incident': {
          const incident = latest.current.incidents.find((i) => i.id === target.id);
          const ambulance = ambulanceIn(useLive.getState().current);
          const location = incident && locateIncident(geometry, incident, ambulance);
          if (!location) break;
          jump(mapCamera(geometry.bounds, location, width, height));
          // the ambulance moves on: keep it in the middle until the user takes over
          if (location.follows) following.current = true;
          break;
        }
      }
    },
    [animate, geometry, release],
  );

  // each request once (the page clears requests when the view changes)
  const handled = useRef(0);
  useEffect(() => {
    if (!command || command.seq === handled.current) return;
    handled.current = command.seq;
    obey(command.target);
  }, [command, obey]);

  useEffect(() => release, [release]);

  /** Call every frame: carries the view along with a followed ambulance. */
  const follow = useCallback(
    (now: number, movedAt: number) => {
      if (!following.current || now - movedAt < MOVE_MS) return;
      const ambulance = ambulanceIn(useLive.getState().current);
      if (!ambulance) {
        following.current = false;
        return;
      }
      const { width, height } = latest.current.area;
      const current = latest.current.camera;
      const centred = mapCamera(
        geometry.bounds,
        { centre: [ambulance.x, ambulance.y], radius: 22 },
        width,
        height,
      );
      const k = current.scale / centred.scale;
      setCamera({
        scale: current.scale, // keep the zoom the user chose
        x: width / 2 - (width / 2 - centred.x) * k,
        y: height / 2 - (height / 2 - centred.y) * k,
      });
    },
    [geometry],
  );

  return { camera, setCamera, release, highlight, follow };
}
