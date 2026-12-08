/** Wagon-stop shelters, school signs and junction name labels. */
import { memo } from 'react';

import type { SignalisedJunction } from '../cameraPresets';
import { toScene } from '../coords';
import { useDisposable } from '../resources';
import type { Post, RoadLayout } from '../scene/roadLayout';
import { textTexture } from '../textures';

/** Turn a group so that its local +x runs along the road. */
const along = (post: Post): number => Math.atan2(post.direction[1], post.direction[0]);

function Shelter({ post }: { post: Post }) {
  return (
    // after this turn local -z is the left of travel, here away from the road
    <group position={toScene(...post.point)} rotation={[0, along(post), 0]}>
      <mesh position={[0, 2.5, 0]} castShadow>
        <boxGeometry args={[5, 0.18, 1.8]} />
        <meshLambertMaterial color="#2f7ed8" />
      </mesh>
      <mesh position={[0, 1.4, -0.75]}>
        <boxGeometry args={[4.6, 1.6, 0.08]} />
        <meshLambertMaterial color="#9fc4e8" transparent opacity={0.65} />
      </mesh>
      {[-2.3, 2.3].map((x) => (
        <mesh key={x} position={[x, 1.25, -0.7]} castShadow>
          <boxGeometry args={[0.14, 2.5, 0.14]} />
          <meshLambertMaterial color="#2b2f36" />
        </mesh>
      ))}
      <mesh position={[0, 0.6, -0.45]}>
        <boxGeometry args={[3.6, 0.12, 0.45]} />
        <meshLambertMaterial color="#8b5a2b" />
      </mesh>
    </group>
  );
}

function Label({
  text,
  position,
  size,
}: {
  text: string;
  position: readonly [number, number, number];
  size: number;
}) {
  const texture = useDisposable(() => textTexture(text), [text]);
  return (
    <sprite position={[...position]} scale={[size, size * 0.1875, 1]}>
      <spriteMaterial map={texture} depthTest={false} />
    </sprite>
  );
}

function FurnitureImpl({
  layout,
  junctions,
  labels = true,
}: {
  layout: RoadLayout;
  junctions: readonly SignalisedJunction[];
  /** False hides every piece of text. */
  labels?: boolean;
}) {
  return (
    <group>
      {layout.shelters.map((post, i) => (
        <Shelter key={i} post={post} />
      ))}
      {labels &&
        layout.schoolSigns.map((post, i) => (
          <group key={i} position={toScene(...post.point)}>
            <mesh position={[0, 1.4, 0]}>
              <cylinderGeometry args={[0.08, 0.08, 2.8, 8]} />
              <meshLambertMaterial color="#2b2f36" />
            </mesh>
            <Label text="SCHOOL" position={[0, 3.2, 0]} size={5} />
          </group>
        ))}
      {labels &&
        junctions.map((j) => (
          <Label
            key={j.id}
            text={j.name}
            position={toScene(j.centre[0], j.centre[1] + 14, 13)}
            size={18}
          />
        ))}
    </group>
  );
}

export const Furniture = memo(FurnitureImpl);
