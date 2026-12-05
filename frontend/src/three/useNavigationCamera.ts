/**
 * Turns what the user asked for (a preset button, a place, an incident, back, zoom) and newly
 * started incidents into camera requests.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Geometry } from '@/api/types';
import type { CurrentIncident } from '@/live/incidents';
import { useLive } from '@/live/store';
import { useSampled } from '@/live/useSampled';
import { ambulanceIn } from '@/navigation/ambulance';
import { decideFocus } from '@/navigation/autoFocus';
import { locateIncident } from '@/navigation/incidentLocation';
import { useNavigation } from '@/navigation/store';
import { viewpoint } from '@/navigation/viewpoint';

import {
  nextJunction,
  overviewPose,
  resolvePreset,
  signalisedJunctions,
  type PresetId,
} from './cameraPresets';
import type { CameraAction, CameraRequest, Interaction } from './cameraRequest';

const ambulanceNow = (s: ReturnType<typeof useLive.getState>) =>
  s.current?.snapshot.vehicles.some((v) => v.type === 'ambulance') ?? false;

export function useNavigationCamera(
  geometry: Geometry,
  incidents: readonly CurrentIncident[],
  incidentsReady: boolean,
) {
  const [request, setRequest] = useState<CameraRequest | null>(null);
  /** The preset button that is "on"; null after a jump to a place or an incident. */
  const [preset, setPreset] = useState<PresetId | null>('overview');
  const [junction, setJunction] = useState(0);
  const interaction = useMemo<Interaction>(() => ({ dragging: false }), []);
  const junctions = useMemo(() => signalisedJunctions(geometry), [geometry]);
  const hasAmbulance = useSampled(ambulanceNow, 300);
  const command = useNavigation((s) => s.command);
  const autoFocus = useNavigation((s) => s.autoFocus);
  const seq = useRef(0);

  const ask = useCallback((action: CameraAction) => {
    seq.current += 1;
    setRequest({ seq: seq.current, action });
  }, []);

  const choosePreset = useCallback(
    (next: PresetId) => {
      const index =
        next === 'junction' && preset === 'junction'
          ? nextJunction(junction, junctions.length)
          : junction;
      setPreset(next);
      setJunction(index);
      ask({ kind: 'preset', preset: next, junction: index });
    },
    [ask, preset, junction, junctions.length],
  );

  // following stops by itself when the ambulance leaves
  useEffect(() => {
    if (preset === 'follow' && resolvePreset(preset, hasAmbulance) !== 'follow') {
      choosePreset('overview');
    }
  }, [preset, hasAmbulance, choosePreset]);

  // requests from the toolbar and the incident list, each once
  const handled = useRef(0);
  useEffect(() => {
    if (!command || command.seq === handled.current) return;
    handled.current = command.seq;
    const { target } = command;
    switch (target.kind) {
      case 'zoom':
      case 'back':
        ask(target);
        break;
      case 'place': {
        const { place } = target;
        setPreset(place.kind === 'overview' ? 'overview' : null);
        ask({
          kind: 'pose',
          pose: place.kind === 'overview' ? overviewPose(geometry) : viewpoint(place),
        });
        break;
      }
      case 'incident': {
        const incident = incidents.find((i) => i.id === target.id);
        const ambulance = ambulanceIn(useLive.getState().current);
        const location = incident && locateIncident(geometry, incident, ambulance);
        if (!location) break;
        if (location.follows) {
          // the ambulance has its own camera: the follow preset
          setPreset('follow');
          ask({ kind: 'preset', preset: 'follow', junction });
        } else {
          setPreset(null);
          ask({ kind: 'pose', pose: viewpoint(location) });
        }
        break;
      }
    }
  }, [command, geometry, incidents, junction, ask]);

  // fly once to an incident that starts while this view is open
  const seen = useRef<ReadonlySet<number> | null>(null);
  const key = JSON.stringify(incidents);
  useEffect(() => {
    if (!incidentsReady) return;
    const current = JSON.parse(key) as CurrentIncident[];
    const ambulance = ambulanceIn(useLive.getState().current);
    const decision = decideFocus({
      seen: seen.current,
      incidents: current,
      enabled: autoFocus,
      dragging: interaction.dragging,
      locatable: (i) => locateIncident(geometry, i, ambulance) !== null,
    });
    seen.current = decision.seen;
    if (decision.focus !== null) {
      useNavigation.getState().go({ kind: 'incident', id: decision.focus });
    }
    // hasAmbulance: an ambulance incident becomes locatable when the vehicle appears
  }, [key, incidentsReady, hasAmbulance, autoFocus, geometry, interaction]);

  const restored = useCallback((value: PresetId | null) => {
    setPreset(value);
  }, []);
  const history = useCallback((can: boolean) => {
    useNavigation.getState().setCanGoBack(can);
  }, []);

  return {
    request,
    preset,
    junctionName: junctions[junction]?.name,
    hasAmbulance,
    choosePreset,
    interaction,
    restored,
    history,
  };
}
