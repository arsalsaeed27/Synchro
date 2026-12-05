/** The committed geometry of the three real networks (sumo/networks/<name>/geometry.json). */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import type { Geometry } from '@/api/types';

export const NETWORKS = ['demo_junction', 'synchro_town', 'murree_road'] as const;

export function realGeometry(name: (typeof NETWORKS)[number]): Geometry {
  const file = resolve(process.cwd(), '..', 'sumo', 'networks', name, 'geometry.json');
  return JSON.parse(readFileSync(file, 'utf-8')) as Geometry;
}
