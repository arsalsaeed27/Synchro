import type { Network } from '@/api/types';
import { number } from '@/lib/format';

/** The metadata of a network: what a user needs to choose one. */
export function NetworkSummary({ network }: { network: Network }) {
  const [minX = 0, minY = 0, maxX = 0, maxY = 0] = network.bounds;
  return (
    <div className="text-sm">
      <p className="font-medium">{network.name}</p>
      <p className="text-muted">{network.title}</p>
      <p className="text-muted">
        {network.junction_names.length} signals: {network.junction_names.join(', ')}
      </p>
      <p className="text-muted">
        {number(maxX - minX, 0)} × {number(maxY - minY, 0)} m
        {network.simulatable ? '' : ' · view only, cannot be simulated'}
      </p>
    </div>
  );
}
