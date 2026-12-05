/**
 * The instanced meshes of one vehicle type: body, brake lights and (ambulance) beacons, all
 * reading the same matrix buffer. Made once, updated in place every frame.
 */
import {
  Color,
  DynamicDrawUsage,
  InstancedBufferAttribute,
  InstancedMesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  type BufferGeometry,
  type Material,
} from 'three';

import { Fleet, paintIndex } from './fleet';
import { modelGeometry } from './modelGeometry';
import type { VehicleModel } from './registry';

const BRAKE_ON = new Color('#ff2a2a');
const BRAKE_OFF = new Color('#4a1212');

export class FleetMeshes {
  readonly fleet: Fleet;
  readonly meshes: InstancedMesh[] = [];
  readonly beacons: MeshBasicMaterial[] = [];
  private readonly matrices: InstancedBufferAttribute;
  private readonly body: InstancedMesh;
  private readonly lights: InstancedMesh;
  private readonly paints: Color[];
  private readonly resources: (BufferGeometry | Material)[] = [];

  constructor(
    private readonly model: VehicleModel,
    detail: boolean,
    shadows: boolean,
  ) {
    this.fleet = new Fleet(model.capacity);
    this.matrices = new InstancedBufferAttribute(this.fleet.matrices, 16);
    this.matrices.setUsage(DynamicDrawUsage);
    this.paints = model.paints.map((p) => new Color(p));
    this.body = this.add(
      modelGeometry(model.parts(detail)),
      new MeshLambertMaterial({ vertexColors: true }),
    );
    this.body.castShadow = shadows;
    this.lights = this.add(
      modelGeometry(model.rearLights.map((p) => ({ ...p, colour: null }))),
      new MeshBasicMaterial(),
    );
    // create the colour buffers before the first render, so the shaders are compiled with them
    this.body.setColorAt(0, BRAKE_OFF);
    this.lights.setColorAt(0, BRAKE_OFF);
    for (const beacon of model.beacons ?? []) {
      const material = new MeshBasicMaterial({ color: beacon.colour ?? '#ffffff' });
      this.add(modelGeometry([{ ...beacon, colour: null }]), material);
      this.beacons.push(material);
    }
  }

  private add(geometry: BufferGeometry, material: Material): InstancedMesh {
    const mesh = new InstancedMesh(geometry, material, this.model.capacity);
    mesh.instanceMatrix = this.matrices;
    mesh.count = 0;
    mesh.frustumCulled = false; // instances are spread over the whole network
    this.meshes.push(mesh);
    this.resources.push(geometry, material);
    return mesh;
  }

  /** Upload what the fleet changed this frame. */
  commit(): void {
    const { fleet } = this;
    for (const mesh of this.meshes) mesh.count = fleet.count;
    if (fleet.last >= fleet.first) {
      this.matrices.clearUpdateRanges();
      this.matrices.addUpdateRange(fleet.first * 16, (fleet.last - fleet.first + 1) * 16);
      this.matrices.needsUpdate = true;
    }
    for (const id of fleet.assigned) this.dress(id);
    for (const slot of fleet.toggled) this.lightUp(slot);
  }

  /** Colours of a slot that was just given to a vehicle. */
  private dress(id: string): void {
    const slot = this.fleet.slotOf(id);
    if (slot === undefined) return;
    const paint = this.paints[paintIndex(id, this.paints.length)];
    if (paint) this.body.setColorAt(slot, paint);
    if (this.body.instanceColor) this.body.instanceColor.needsUpdate = true;
    this.lightUp(slot);
  }

  private lightUp(slot: number): void {
    this.lights.setColorAt(slot, this.fleet.isBraking(slot) ? BRAKE_ON : BRAKE_OFF);
    if (this.lights.instanceColor) this.lights.instanceColor.needsUpdate = true;
  }

  dispose(): void {
    // InstancedMesh.dispose frees the instance buffers; geometry and material are separate
    for (const mesh of this.meshes) mesh.dispose();
    for (const resource of this.resources) resource.dispose();
  }
}
