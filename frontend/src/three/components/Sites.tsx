/** Offices as glass towers, schools as long yellow blocks with a flag. No text. */
import type { ThreeEvent } from '@react-three/fiber';
import { useRef } from 'react';

import { useNavigation } from '@/navigation/store';

import { toScene } from '../coords';
import { siteClick, type Site } from '../scene/sites';

function Office() {
  return (
    <group>
      <mesh position={[0, 11, 0]} castShadow receiveShadow>
        <boxGeometry args={[16, 22, 11]} />
        <meshLambertMaterial color="#2f6f9f" />
      </mesh>
      {[4, 8, 12, 16, 20].map((y) => (
        <mesh key={y} position={[0, y, 0]}>
          <boxGeometry args={[16.2, 1.6, 11.2]} />
          <meshLambertMaterial color="#a8d4f0" emissive="#23485f" />
        </mesh>
      ))}
    </group>
  );
}

function School() {
  return (
    <group>
      <mesh position={[0, 3.5, 0]} castShadow receiveShadow>
        <boxGeometry args={[22, 7, 10]} />
        <meshLambertMaterial color="#f2c94c" />
      </mesh>
      <mesh position={[0, 7.4, 0]}>
        <boxGeometry args={[23, 0.8, 11]} />
        <meshLambertMaterial color="#b3261e" />
      </mesh>
      <mesh position={[9, 11, 0]}>
        <cylinderGeometry args={[0.15, 0.15, 7, 8]} />
        <meshLambertMaterial color="#d8dde3" />
      </mesh>
      <mesh position={[10.4, 13.6, 0]}>
        <boxGeometry args={[2.6, 1.6, 0.1]} />
        <meshLambertMaterial color="#1f7a3a" />
      </mesh>
    </group>
  );
}

export function Sites({ sites }: { sites: readonly Site[] }) {
  const open = useRef<string | null>(null);
  const go = useNavigation((s) => s.go);
  const pick = (event: ThreeEvent<MouseEvent>, site: Site) => {
    event.stopPropagation();
    if (event.delta > 6) return; // that was a drag to turn the view, not a click
    const next = siteClick(site, open.current);
    open.current = next.open;
    go(next.target);
  };
  return (
    <group>
      {sites.map((site, i) => (
        <group
          key={i}
          position={toScene(...site.centre)}
          // local x runs along the road
          rotation={[0, Math.atan2(site.direction[1], site.direction[0]), 0]}
          onClick={(event) => {
            pick(event, site);
          }}
          onPointerOver={() => {
            document.body.style.cursor = 'pointer';
          }}
          onPointerOut={() => {
            document.body.style.cursor = '';
          }}
        >
          {site.type === 'office' ? <Office /> : <School />}
        </group>
      ))}
    </group>
  );
}
