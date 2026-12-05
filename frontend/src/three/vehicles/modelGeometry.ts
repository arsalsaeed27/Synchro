/** Merge the parts of a vehicle model into one geometry with vertex colours. */
import { BoxGeometry, BufferAttribute, Color, CylinderGeometry, type BufferGeometry } from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

import type { Part } from './registry';

function piece(part: Part): BufferGeometry {
  const [a, b, c] = part.size;
  const geometry =
    part.shape === 'wheel'
      ? new CylinderGeometry(a, a, b, 10).rotateZ(Math.PI / 2)
      : new BoxGeometry(a, b, c);
  geometry.translate(...part.at);
  // white parts take the vehicle's own colour (instance colour times vertex colour)
  const { r, g, b: blue } = new Color(part.colour ?? '#ffffff');
  const count = geometry.getAttribute('position').count;
  const colours = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) colours.set([r, g, blue], i * 3);
  geometry.setAttribute('color', new BufferAttribute(colours, 3));
  return geometry;
}

export function modelGeometry(parts: readonly Part[]): BufferGeometry {
  const pieces = parts.map(piece);
  const merged = mergeGeometries(pieces);
  for (const p of pieces) p.dispose();
  return merged;
}
