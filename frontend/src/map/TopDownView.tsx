/** The 2D live view: static map once, signals and vehicles redrawn every animation frame. */
import type Konva from 'konva';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Layer, Line, Shape, Stage } from 'react-konva';

import { useLive } from '@/live/store';

import { drawSignals, drawVehicles } from './draw';
import { fit, projector, size, xy } from './geometry';
import { interpolate } from './interpolate';
import { COLOURS, SPEED_LEGEND, TYPE_COLOURS, type ColourMode } from './palette';
import { StaticLayer } from './StaticLayer';
import type { ViewProps } from './viewModes';

const ZOOM_STEP = 1.2;

export function TopDownView({ geometry, incidentEdges }: ViewProps) {
  const box = useRef<HTMLDivElement>(null);
  const moving = useRef<Konva.Layer>(null);
  const [area, setArea] = useState({ width: 800, height: 520 });
  const [camera, setCamera] = useState(() => fit(geometry.bounds, 800, 520));
  const [mode, setMode] = useState<ColourMode>('speed');

  const showAll = useCallback(() => {
    const element = box.current;
    if (!element) return;
    const [w, h] = size(geometry.bounds);
    const width = element.clientWidth || 800;
    // as tall as the network needs at this width, within sensible limits
    const height = Math.min(640, Math.max(420, Math.round((width * h) / w) + 32));
    setArea({ width, height });
    setCamera(fit(geometry.bounds, width, height, 48)); // room for the junction names
  }, [geometry]);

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
      moving.current?.batchDraw();
      handle = requestAnimationFrame(tick);
    });
    return () => {
      cancelAnimationFrame(handle);
    };
  }, []);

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
    },
    [geometry, mode],
  );

  const zoom = (event: Konva.KonvaEventObject<WheelEvent>) => {
    event.evt.preventDefault();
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

  const project = projector(geometry.bounds);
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
      <div ref={box} className="overflow-hidden rounded-lg border border-border bg-bg">
        <Stage
          width={area.width}
          height={area.height}
          scaleX={camera.scale}
          scaleY={camera.scale}
          x={camera.x}
          y={camera.y}
          draggable
          onDragEnd={(e) => {
            const stage = e.target;
            setCamera((c) => ({ ...c, x: stage.x(), y: stage.y() }));
          }}
          onWheel={zoom}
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
