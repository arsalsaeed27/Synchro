/** All facades, shop fronts and roof tanks of a city merged into a few geometries. */
import { BoxGeometry, BufferAttribute, Color, CylinderGeometry, type BufferGeometry } from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

import { toScene } from '../coords';
import type { Building } from '../scene/placement';

function paint(geometry: BufferGeometry, colour: string): BufferGeometry {
  const { r, g, b } = new Color(colour);
  const count = geometry.getAttribute('position').count;
  const colours = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) colours.set([r, g, b], i * 3);
  geometry.setAttribute('color', new BufferAttribute(colours, 3));
  return geometry;
}

/** Windows every 6 m along a wall and one row per 3.5 m floor; roofs sample a blank spot. */
function windowUvs(box: BoxGeometry, width: number, height: number, depth: number): void {
  const uv = box.getAttribute('uv');
  // BoxGeometry has four vertices per face, in the order +x, -x, +y, -y, +z, -z
  for (let i = 0; i < uv.count; i += 1) {
    const face = Math.floor(i / 4);
    if (face === 2 || face === 3) uv.setXY(i, 0.02, 0.5);
    else {
      const across = face < 2 ? depth : width;
      uv.setXY(i, (uv.getX(i) * across) / 6, (uv.getY(i) * height) / 3.5);
    }
  }
}

function placed(geometry: BufferGeometry, b: Building, x: number, y: number, z: number) {
  geometry.translate(x, y, z); // building-local: x along the road, +z towards it
  geometry.rotateY(Math.atan2(b.direction[1], b.direction[0]));
  const [cx, , cz] = toScene(...b.centre);
  geometry.translate(cx, 0, cz);
  return geometry;
}

const merge = (parts: BufferGeometry[]): BufferGeometry => {
  if (!parts.length) return new BoxGeometry(0, 0, 0);
  const merged = mergeGeometries(parts);
  for (const part of parts) part.dispose();
  return merged;
};

export function buildingGeometries(buildings: readonly Building[], detail: boolean) {
  const walls: BufferGeometry[] = [];
  const trim: BufferGeometry[] = [];
  buildings.forEach((b, index) => {
    const box = new BoxGeometry(b.width, b.height, b.depth);
    windowUvs(box, b.width, b.height, b.depth);
    walls.push(placed(paint(box, b.colour), b, 0, b.height / 2, 0));
    if (b.shop) {
      const sign = new BoxGeometry(b.width * 0.9, 1.1, 0.35);
      trim.push(placed(paint(sign, b.shop), b, 0, 3.4, b.depth / 2 + 0.18));
      const door = new BoxGeometry(b.width * 0.75, 2.4, 0.12);
      trim.push(placed(paint(door, '#39424e'), b, 0, 1.2, b.depth / 2 + 0.07));
    }
    if (b.kind === 'school') {
      const band = new BoxGeometry(b.width + 0.2, 0.7, b.depth + 0.2);
      trim.push(placed(paint(band, '#f2c94c'), b, 0, b.height - 0.35, 0));
    } else if (detail && index % 5 !== 0) {
      // rooftop water tanks, a fixed pattern so every load looks the same
      const tank = new CylinderGeometry(0.9, 0.9, 1.4, 8);
      const colour = ['#23262a', '#eeeeee', '#2b6cb0'][index % 3] ?? '#eeeeee';
      trim.push(placed(paint(tank, colour), b, b.width * 0.2, b.height + 0.7, -b.depth * 0.15));
    }
  });
  return [merge(walls), merge(trim)] as const;
}
