/** Where each signal head's pole and lamps stand, from the stop-line positions in the geometry. */
import type { Geometry } from '@/api/types';
import { xy, type XY } from '@/map/geometry';

import { add, dot, leftOf, length, scale, sub } from './planar';
import { roadModel } from './roadModel';

export interface SignalMount {
  readonly tlsId: string;
  readonly approach: string;
  /** Over the stop line: where the lamps hang. */
  readonly head: XY;
  /** At the kerb, on the left of the approaching traffic. */
  readonly pole: XY;
  /** Direction of travel of the traffic that obeys this head. */
  readonly forward: XY;
  readonly pedestrian: boolean;
}

export function signalMounts(geometry: Geometry): SignalMount[] {
  const { lanes } = roadModel(geometry); // footpaths too: the pole stands beyond them
  return geometry.tls.flatMap((tls) =>
    tls.heads.map((head): SignalMount => {
      const at: XY = [head.x, head.y];
      const radians = (head.angle * Math.PI) / 180;
      const forward: XY = [Math.sin(radians), Math.cos(radians)];
      const left = leftOf(forward);
      const pedestrian = head.approach === 'P';
      let pole = at;
      if (!pedestrian) {
        // the kerb side of the widest part of this approach: lanes ending beside the head
        let reach = 1.6;
        for (const lane of lanes) {
          const end = lane.line.at(-1);
          if (!end) continue;
          const offset = sub(xy(end), at);
          if (Math.abs(dot(offset, forward)) > 4 || length(offset) > 12) continue;
          reach = Math.max(reach, dot(offset, left) + lane.width / 2);
        }
        pole = add(at, scale(left, reach + 0.8));
      }
      return { tlsId: tls.id, approach: head.approach, head: at, pole, forward, pedestrian };
    }),
  );
}
