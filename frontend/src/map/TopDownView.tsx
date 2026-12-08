/** The 2D live view: static map once, signals and vehicles redrawn every animation frame. */
import type Konva from 'konva';
import { useCallback, useEffect, useRef, useState, useMemo } from 'react';
import { Layer, Line, Shape, Stage } from 'react-konva';

import { useLive } from '@/live/store';
import { ambulanceIn } from '@/navigation/ambulance';
import { useNavigation } from '@/navigation/store';
import { RoadCard } from '@/components/RoadCard';
import { edgeAt, roadNames } from '@/map/roadName';
import { useIncidentMarkers } from '@/navigation/useIncidentMarkers';

import { drawMarkers, drawSignals, drawVehicles, type MapMarker } from './draw';
import { fit, projector, size, xy } from './geometry';
import { interpolate } from './interpolate';
import { COLOURS, SPEED_LEGEND, TYPE_COLOURS, type ColourMode } from './palette';
import { StaticLayer } from './StaticLayer';
import { useMapNavigation } from './useMapNavigation';
import type { ViewProps } from './viewModes';

const ZOOM_STEP = 1.2;

export function TopDownView({ geometry, incidentEdges, incidents }: ViewProps) {
  const box = useRef<HTMLDivElement>(null);
  const moving = useRef<Konva.Layer>(null);
  const [area, setArea] = useState({ width: 800, height: 520 });
  const [mode, setMode] = useState<ColourMode>('speed');
  const { camera, setCamera, release, highlight, follow } = useMapNavigation(
    geometry,
    incidents,
    area,
  );
  const markers = useIncidentMarkers(geometry, incidents);
  const [hovered, setHovered] = useState<string | null>(null);
  const selected = useNavigation((s) => s.selected);
  const pinch = useRef(0);
  const jumped = useRef(0);
  const seq = useNavigation((s) => s.command?.seq ?? 0);
  useEffect(() => {
    jumped.current = performance.now();
  }, [seq]);

  const showAll = useCallback(() => {
    const element = box.current;
    if (!element) return;
    const [w, h] = size(geometry.bounds);
    const width = element.clientWidth || 800;
    // as tall as the network needs at this width, within sensible limits
    const height = Math.min(640, Math.max(420, Math.round((width * h) / w) + 32));
    setArea({ width, height });
    release();
    setCamera(fit(geometry.bounds, width, height, 48)); // room for the junction names
  }, [geometry, release, setCamera]);

  useEffect(() => {
    showAll();
    window.addEventListener('resize', showAll);
    return () => {
      window.removeEventListener('resize', showAll);
    };
  }, [showAll]);

  // redraw on the browser's own clock; the store is read directly, so React does not re-render
  useEffect(() => {
    let handle = requestAnimationFrame(function tick() {
      follow(performance.now(), jumped.current);
      moving.current?.batchDraw();
      handle = requestAnimationFrame(tick);
    });
    return () => {
      cancelAnimationFrame(handle);
    };
  }, [follow]);

  const scene = useCallback(
    (context: Konva.Context, shape: Konva.Shape) => {
      const { previous, current } = useLive.getState();
      const ctx = context._context;
      const scale = shape.getStage()?.scaleX() ?? 1;
      const now = performance.now();
      drawSignals(ctx, geometry, current?.snapshot.signals ?? {}, scale);
      if (current) {
        const vehicles = interpolate(previous, current, now);
        drawVehicles(ctx, geometry, vehicles, mode, scale, now);
      }
      const marks: MapMarker[] = markers.fixed.map((m) => ({
        x: m.centre[0],
        y: m.centre[1],
        label: m.label,
        selected: m.id === selected,
      }));
      const ambulance = ambulanceIn(current);
      if (ambulance && markers.moving.length) {
        const chosen = selected !== null && markers.moving.includes(selected);
        marks.push({ x: ambulance.x, y: ambulance.y, label: 'Ambulance', selected: chosen });
      }
      const place = highlight.current;
      if (place && place.until > now) {
        const [x, y] = place.centre;
        marks.push({ x, y, label: '', selected: true });
      }
      drawMarkers(ctx, geometry, marks, scale, now);
    },
    [geometry, mode, markers, selected, highlight],
  );

  const zoom = (event: Konva.KonvaEventObject<WheelEvent>) => {
    event.evt.preventDefault();
    release();
    const pointer = event.target.getStage()?.getPointerPosition();
    if (!pointer) return;
    const factor = event.evt.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
    setCamera((c) => {
      const scale = Math.min(12, Math.max(0.2, c.scale * factor));
      // keep the point under the cursor where it is
      const k = scale / c.scale;
      return { scale, x: pointer.x - (pointer.x - c.x) * k, y: pointer.y - (pointer.y - c.y) * k };
    });
  };

  // two fingers: zoom about the point between them
  const onPinch = (event: Konva.KonvaEventObject<TouchEvent>) => {
    const [a, b] = [event.evt.touches[0], event.evt.touches[1]];
    const stage = event.target.getStage();
    if (!a || !b || !stage) return;
    event.evt.preventDefault();
    release();
    stage.stopDrag();
    const distance = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    const rect = stage.container().getBoundingClientRect();
    const middle = {
      x: (a.clientX + b.clientX) / 2 - rect.left,
      y: (a.clientY + b.clientY) / 2 - rect.top,
    };
    const factor = pinch.current ? distance / pinch.current : 1;
    pinch.current = distance;
    setCamera((c) => {
      const scale = Math.min(12, Math.max(0.2, c.scale * factor));
      const k = scale / c.scale;
      return { scale, x: middle.x - (middle.x - c.x) * k, y: middle.y - (middle.y - c.y) * k };
    });
  };

  const project = projector(geometry.bounds);
  const names = useMemo(() => roadNames(geometry), [geometry]);
  const legend =
    mode === 'speed'
      ? SPEED_LEGEND
      : Object.entries(TYPE_COLOURS).map(([label, colour]) => ({ label, colour }));

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-3 text-sm text-muted">
        <label className="flex items-center gap-2">
          Colour vehicles by
          <select
            className="input w-auto"
            value={mode}
            onChange={(e) => {
              setMode(e.target.value === 'type' ? 'type' : 'speed');
            }}
          >
            <option value="speed">speed</option>
            <option value="type">type</option>
          </select>
        </label>
        <button type="button" className="btn-secondary" onClick={showAll}>
          Fit network
        </button>
        {legend.map((item) => (
          <span key={item.label} className="flex items-center gap-1">
            <span className="h-3 w-3 rounded-sm" style={{ backgroundColor: item.colour }} />
            {item.label}
          </span>
        ))}
        <span>Scroll to zoom, drag to move.</span>
      </div>
      <div ref={box} className="relative overflow-hidden rounded-lg border border-border bg-bg">
        <RoadCard text={hovered ? (names.get(hovered) ?? null) : null} />
        <Stage
          width={area.width}
          height={area.height}
          scaleX={camera.scale}
          scaleY={camera.scale}
          x={camera.x}
          y={camera.y}
          draggable
          onDragStart={release}
          onTouchMove={onPinch}
          onTouchEnd={() => {
            pinch.current = 0;
          }}
          onDragEnd={(e) => {
            const stage = e.target;
            setCamera((c) => ({ ...c, x: stage.x(), y: stage.y() }));
          }}
          onWheel={zoom}
          onMouseMove={(e) => {
            const pointer = e.target.getStage()?.getPointerPosition();
            if (!pointer) return;
            // screen -> map -> SUMO metres (the inverse of projector)
            const [originX, originY] = project(0, 0);
            const x = (pointer.x - camera.x) / camera.scale - originX;
            const y = originY - (pointer.y - camera.y) / camera.scale;
            setHovered(edgeAt(geometry, [x, y]));
          }}
          onMouseLeave={() => {
            setHovered(null);
          }}
        >
          <StaticLayer geometry={geometry} scale={camera.scale} />
          <Layer listening={false}>
            {geometry.lanes
              .filter((lane) => incidentEdges.has(lane.edge))
              .map((lane) => (
                <Line
                  key={lane.id}
                  points={lane.shape.flatMap((p) => [...project(...xy(p))])}
                  stroke={COLOURS.amber}
                  strokeWidth={lane.width}
                  dash={[3, 3]}
                  opacity={0.8}
                />
              ))}
          </Layer>
          <Layer ref={moving} listening={false}>
            <Shape sceneFunc={scene} />
          </Layer>
        </Stage>
      </div>
    </div>
  );
}
