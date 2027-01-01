// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * Builds a scene file in Three.js. Counterpart of `reelforge/blender_scripts/build_scene.py`:
 * both must place, aim and light things the same way.
 */
import * as THREE from "three";
import { EXRLoader } from "three/examples/jsm/loaders/EXRLoader.js";
import { HDRLoader } from "three/examples/jsm/loaders/HDRLoader.js";
import { RectAreaLightUniformsLib } from "three/examples/jsm/lights/RectAreaLightUniformsLib.js";
import { clone as cloneModel } from "three/examples/jsm/utils/SkeletonUtils.js";
import { verticalFov } from "./camera";
import type { SceneFiles } from "./files";
import { loadGltf, type LoadedGltf } from "./gltf";
import {
  cameraState,
  channelKeyframes,
  directionToSun,
  kelvinToLinear,
  lookAtMatrix,
  sampleChannels,
  toEuler,
  type CameraState,
  type Channels,
} from "./motion";
import {
  frameCount,
  SceneError,
  type AssetSpec,
  type CameraSpec,
  type ColorSpec,
  type Issue,
  type LightSpec,
  type MaterialSpec,
  type PrimitiveFallback,
  type Scene,
  type ShapeName,
  type SkySpec,
  type Vec3,
  type WorldSpec,
} from "./scene";
import { skyTexture } from "./sky";

/** A scene file as Three.js objects, posed at one moment at a time. */
export interface BuiltScene {
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  /** Move everything to time `t` in seconds and return the camera's state there. */
  setTime(t: number): CameraState;
  dispose(): void;
}

// As fine as the shapes in `rf_shapes.py`, so outlines match.
const SEGMENTS = 96;
const RINGS = 48;

/** A primitive with the same size, UVs and centre as in the Blender render. */
export function primitiveGeometry(shape: ShapeName, size: Vec3): THREE.BufferGeometry {
  const unit = () => {
    switch (shape) {
      case "plane":
        return new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
      case "cube":
        return new THREE.BoxGeometry(1, 1, 1);
      case "sphere":
        return new THREE.SphereGeometry(0.5, SEGMENTS, RINGS);
      case "cylinder":
        return new THREE.CylinderGeometry(0.5, 0.5, 1, SEGMENTS);
      case "cone":
        return new THREE.ConeGeometry(0.5, 1, SEGMENTS);
    }
  };
  return unit().scale(...size);
}

async function loadImage(uri: string, url: string): Promise<THREE.Texture> {
  const extension = uri.slice(uri.lastIndexOf(".") + 1).toLowerCase();
  if (extension === "hdr") return new HDRLoader().loadAsync(url);
  if (extension === "exr") return new EXRLoader().loadAsync(url);
  const texture = await new THREE.TextureLoader().loadAsync(url);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

/** The files of a scene's assets. A file that is missing or unreadable becomes a warning. */
class Assets {
  private specs: Map<string, AssetSpec>;
  private loading = new Map<string, Promise<unknown>>();

  constructor(
    assets: AssetSpec[],
    private files: SceneFiles,
    private warnings: Issue[],
  ) {
    this.specs = new Map(assets.map((a) => [a.id, a]));
  }

  /** What to show without the file. The asset's type, checked by `parseScene`, decides `T`. */
  fallback<T extends AssetSpec["fallback"]>(id: string): T {
    return this.specs.get(id)!.fallback as T;
  }

  /** Load an asset once. Null means: use the fallback. */
  private load<T>(id: string, read: (uri: string, url: string) => Promise<T>): Promise<T | null> {
    const warn = (message: string) => {
      this.warnings.push({ severity: "warning", path: `asset ${id}`, message });
      return null;
    };
    const start = async () => {
      const { uri } = this.specs.get(id)!;
      try {
        const url = await this.files.find(uri);
        return url ? await read(uri, url) : warn(`file not found, the fallback is used: ${uri}`);
      } catch (error) {
        return warn(`cannot be shown, the fallback is used: ${uri} (${describe(error)})`);
      }
    };
    if (!this.loading.has(id)) this.loading.set(id, start());
    return this.loading.get(id) as Promise<T | null>;
  }

  image(id: string): Promise<THREE.Texture | null> {
    return this.load(id, loadImage);
  }

  /** An image for a surface; `data` is true for roughness and normals, which are not colours. */
  async texture(id: string, data: boolean): Promise<THREE.Texture | null> {
    const image = await this.image(id);
    if (!image) return null;
    const texture = image.clone(); // one image may be used both as colour and as data
    if (data) texture.colorSpace = THREE.NoColorSpace;
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.anisotropy = 8;
    texture.needsUpdate = true;
    return texture;
  }

  model(id: string): Promise<LoadedGltf | null> {
    return this.load(id, (uri, url) => loadGltf(this.files, uri, url));
  }
}

const describe = (error: unknown) => (error instanceof Error ? error.message : "cannot be read");

async function makeMaterial(spec: MaterialSpec, assets: Assets): Promise<THREE.Material> {
  const material = new THREE.MeshStandardMaterial({
    color: spec.color,
    roughness: spec.roughness,
    metalness: spec.metallic,
    side: THREE.DoubleSide, // Cycles always renders both sides
  });
  if (spec.color_texture) {
    material.map = await assets.texture(spec.color_texture, false);
    material.color.set(material.map ? "#ffffff" : assets.fallback<ColorSpec>(spec.color_texture).color);
  }
  if (spec.roughness_texture) {
    material.roughnessMap = await assets.texture(spec.roughness_texture, true);
    const { color } = assets.fallback<ColorSpec>(spec.roughness_texture);
    material.roughness = material.roughnessMap ? 1 : parseInt(color.slice(3, 5), 16) / 255;
  }
  if (spec.normal_texture) {
    material.normalMap = await assets.texture(spec.normal_texture, true); // null leaves it flat
  }
  return material;
}

async function makeModel(id: string, assets: Assets): Promise<THREE.Object3D> {
  const group = new THREE.Group();
  const model = await assets.model(id);
  if (model) return group.add(cloneModel(model.root));
  const { shape, size, color } = assets.fallback<PrimitiveFallback>(id);
  const look: MaterialSpec = { color, roughness: 0.5, metallic: 0 };
  const mesh = new THREE.Mesh(primitiveGeometry(shape, size), await makeMaterial(look, assets));
  // Models normally have their origin at the base, so the stand-in does too.
  if (shape !== "plane") mesh.position.y = size[1] / 2;
  return group.add(mesh);
}

/** One colour in every direction. A texture, because Three.js does not tone-map a plain colour. */
function colorTexture(color: string): THREE.Texture {
  const [width, height] = [64, 32];
  const { r, g, b } = new THREE.Color(color);
  const data = new Float32Array(width * height * 4);
  for (let i = 0; i < data.length; i += 4) data.set([r, g, b, 1], i);
  const texture = new THREE.DataTexture(data, width, height, THREE.RGBAFormat, THREE.FloatType);
  texture.needsUpdate = true;
  return texture;
}

async function addWorld(scene: THREE.Scene, spec: WorldSpec, assets: Assets): Promise<void> {
  const image = spec.type === "hdri" ? await assets.image(spec.asset) : null;
  const plain = spec.type === "hdri" ? assets.fallback<SkySpec | ColorSpec>(spec.asset) : spec;
  let texture = image;
  if (!texture) {
    texture =
      plain.type === "sky"
        ? skyTexture(plain.sun_elevation_deg, plain.sun_azimuth_deg)
        : colorTexture(plain.color);
  }
  texture.mapping = THREE.EquirectangularReflectionMapping;
  scene.background = scene.environment = texture;
  scene.backgroundIntensity = scene.environmentIntensity = spec.strength;
  if (image && spec.type === "hdri") {
    const turn = -THREE.MathUtils.degToRad(spec.rotation_deg); // clockwise seen from above
    scene.backgroundRotation.set(0, turn, 0);
    scene.environmentRotation.set(0, turn, 0);
  }
}

/** A light that puts as much light on a surface as the same light does in Blender. */
export function makeLight(spec: LightSpec): THREE.Light {
  const color =
    spec.temperature_k === undefined
      ? new THREE.Color(spec.color ?? "#ffffff")
      : kelvinToLinear(spec.temperature_k);
  if (spec.type === "sun") {
    const sun = new THREE.DirectionalLight(color, spec.irradiance_w_m2);
    sun.position.set(...directionToSun(spec.elevation_deg, spec.azimuth_deg));
    return sun;
  }
  const perSteradian = spec.power_w / (4 * Math.PI);
  let light: THREE.Light;
  if (spec.type === "point") {
    light = new THREE.PointLight(color, perSteradian);
  } else if (spec.type === "spot") {
    const angle = THREE.MathUtils.degToRad(spec.cone_deg) / 2;
    const spot = new THREE.SpotLight(color, perSteradian, 0, angle, spec.softness);
    spot.target.position.set(...spec.look_at);
    light = spot;
  } else {
    const radiance = spec.power_w / (spec.width_m * spec.height_m * Math.PI);
    light = new THREE.RectAreaLight(color, radiance, spec.width_m, spec.height_m);
    light.quaternion.setFromRotationMatrix(lookAtMatrix(spec.position, spec.look_at));
  }
  light.position.set(...spec.position);
  return light;
}

// Every shadow map takes one of the 16 textures a surface may use.
const MAX_SHADOWS = 4;
const SHADOW_SIZE = 4096;

/** Keeps the sun's shadow map around what the camera looks at, so big scenes stay sharp. */
class SunShadow {
  private towards: THREE.Vector3;
  private rotation: THREE.Matrix4;
  private distance: number;

  constructor(
    private sun: THREE.DirectionalLight,
    private radius: number,
  ) {
    this.towards = sun.position.clone();
    this.rotation = lookAtMatrix(this.towards.toArray(), [0, 0, 0]);
    this.distance = 10 * radius;
    const { camera, mapSize } = sun.shadow;
    camera.left = camera.bottom = -radius;
    camera.right = camera.top = radius;
    camera.near = 0;
    camera.far = 2 * this.distance;
    mapSize.set(SHADOW_SIZE, SHADOW_SIZE);
    // Without these a surface would shade itself in stripes. Both are about 1.5 shadow pixels.
    const pixel = (2 * radius) / SHADOW_SIZE;
    sun.shadow.normalBias = 1.5 * pixel;
    sun.shadow.bias = (-1.5 * pixel) / camera.far;
  }

  follow(centre: THREE.Vector3): void {
    // Move in whole shadow pixels, or edges would shimmer while the camera moves.
    const pixel = (2 * this.radius) / SHADOW_SIZE;
    const inverse = this.rotation.clone().transpose();
    const at = centre.clone().applyMatrix4(inverse).divideScalar(pixel).round();
    at.multiplyScalar(pixel).applyMatrix4(this.rotation);
    this.sun.target.position.copy(at);
    this.sun.position.copy(at).addScaledVector(this.towards, this.distance);
    this.sun.target.updateMatrixWorld();
  }
}

function addLights(scene: THREE.Scene, specs: LightSpec[], shadowRadius: number): SunShadow[] {
  RectAreaLightUniformsLib.init();
  const suns: SunShadow[] = [];
  const lights = specs.map(makeLight);
  for (const light of lights) {
    scene.add(light);
    if ("target" in light) scene.add(light.target as THREE.Object3D);
  }
  const casters = lights.filter((l) => l.intensity > 0 && !(l instanceof THREE.RectAreaLight));
  const rank = (l: THREE.Light) => (l instanceof THREE.DirectionalLight ? Infinity : l.intensity);
  casters.sort((a, b) => (rank(a) === rank(b) ? 0 : rank(b) - rank(a)));
  for (const light of casters.slice(0, MAX_SHADOWS)) {
    light.castShadow = true;
    if (light instanceof THREE.DirectionalLight) suns.push(new SunShadow(light, shadowRadius));
    else {
      const { shadow } = light as THREE.PointLight | THREE.SpotLight;
      shadow.mapSize.set(1024, 1024);
      shadow.normalBias = 0.03;
      shadow.bias = -0.0005;
    }
  }
  return suns;
}

/** Point a Three.js camera the way the Blender camera is at that moment. */
export function applyCamera(
  camera: THREE.PerspectiveCamera,
  spec: CameraSpec,
  state: CameraState,
  aspect: number,
): void {
  camera.position.set(...state.position);
  camera.quaternion.setFromRotationMatrix(state.rotation);
  camera.aspect = aspect;
  camera.fov = verticalFov(state.lensMm, aspect, spec.sensor_mm, spec.sensor_fit);
  camera.near = spec.clip_near_m;
  camera.far = spec.clip_far_m;
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

/** How far away the camera's subject is, for shadows. */
const subjectDistance = (state: CameraState) => state.focusM ?? 10;

function disposeAll(scene: THREE.Scene): void {
  const textures = new Set<THREE.Texture>();
  if (scene.background instanceof THREE.Texture) textures.add(scene.background);
  scene.traverse((object) => {
    if (object instanceof THREE.Light) object.dispose();
    if (!(object instanceof THREE.Mesh)) return;
    object.geometry.dispose();
    for (const material of [object.material].flat() as THREE.Material[]) {
      for (const value of Object.values(material)) {
        if (value instanceof THREE.Texture) textures.add(value);
      }
      material.dispose();
    }
  });
  for (const texture of textures) texture.dispose();
}

/**
 * Build a scene from {@link parseScene}. Missing assets are replaced by their fallback and added
 * to `warnings`; a problem with the glTF throws a {@link SceneError}.
 */
export async function buildScene(
  spec: Scene,
  files: SceneFiles,
  warnings: Issue[] = [],
): Promise<BuiltScene> {
  const scene = new THREE.Scene();
  const assets = new Assets(spec.assets, files, warnings);
  const aspect = spec.clip.width / spec.clip.height;

  // Look at every frame first: a camera can run into its look_at point half way.
  let farthest = 0;
  for (let n = 0; n < frameCount(spec); n++) {
    farthest = Math.max(farthest, subjectDistance(cameraState(spec.camera, n / spec.clip.fps)));
  }

  let gltf: LoadedGltf | undefined;
  if (spec.gltf) {
    const { uri } = spec.gltf;
    try {
      const url = await files.find(uri);
      if (!url) throw new Error("file not found");
      gltf = await loadGltf(files, uri, url);
    } catch (error) {
      const message = `${uri}: ${describe(error)}`;
      throw new SceneError("The glTF file cannot be used", [
        { severity: "error", path: "gltf.uri", message },
      ]);
    }
    scene.add(gltf.root);
  }

  const objects = new Map<string, THREE.Object3D>();
  for (const item of spec.objects) {
    const object =
      item.type === "model"
        ? await makeModel(item.asset, assets)
        : new THREE.Mesh(
            primitiveGeometry(item.shape, item.size),
            await makeMaterial(item.material, assets),
          );
    object.name = item.id;
    object.position.set(...item.position);
    toEuler(item.rotation_deg, object.rotation);
    object.scale.set(...item.scale);
    objects.set(item.id, object);
    scene.add(object);
  }
  scene.traverse((object) => {
    object.castShadow = object.receiveShadow = true;
    // A skinned mesh moves without its bounding sphere, which would make it vanish.
    if (object instanceof THREE.SkinnedMesh) object.frustumCulled = false;
  });

  await addWorld(scene, spec.world, assets);
  const suns = addLights(scene, spec.lights, THREE.MathUtils.clamp(2.5 * farthest, 5, 200));

  const moving: { target: THREE.Object3D; channels: Channels }[] = [];
  spec.motion.forEach((track, n) => {
    let target = track.object === undefined ? undefined : objects.get(track.object);
    if (track.node !== undefined && gltf) {
      const count = gltf.countNamed(track.node);
      if (count !== 1) {
        const message = `${count || "no"} nodes are named "${track.node}" in the glTF`;
        throw new SceneError("The glTF file does not fit the scene", [
          { severity: "error", path: `motion[${n}].node`, message },
        ]);
      }
      if (gltf.isJoint(track.node)) {
        const message = `"${track.node}" is part of a skeleton; the Blender render cannot move it yet`;
        warnings.push({ severity: "warning", path: `motion[${n}].node`, message });
      }
      target = gltf.node(track.node);
    }
    if (target) moving.push({ target, channels: channelKeyframes(track.keyframes) });
  });

  const camera = new THREE.PerspectiveCamera();
  const built: BuiltScene = {
    scene,
    camera,
    setTime(t) {
      for (const { target, channels } of moving) {
        const now = sampleChannels(channels, t);
        if (now.position) target.position.set(...now.position);
        if (now.rotation_deg) toEuler(now.rotation_deg, target.rotation);
        if (now.scale) target.scale.set(...now.scale);
      }
      const state = cameraState(spec.camera, t);
      applyCamera(camera, spec.camera, state, aspect);
      const ahead = new THREE.Vector3(0, 0, -subjectDistance(state)).applyMatrix4(camera.matrixWorld);
      for (const sun of suns) sun.follow(ahead);
      return state;
    },
    dispose: () => disposeAll(scene),
  };
  built.setTime(0);
  return built;
}
