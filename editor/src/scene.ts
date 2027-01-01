// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** Scene files: types, and the rules across fields. TypeScript side of `reelforge.scene_file`. */
import { normalise, schemaIssues, type Issue } from "./schema";

export type { Issue } from "./schema";
export type Vec3 = [number, number, number];
export type Interpolation = "linear" | "ease" | "hold";
export type ShapeName = "plane" | "cube" | "sphere" | "cylinder" | "cone";

// The types below describe a scene after `parseScene`, with every default filled in.

export interface Keyframe {
  t: number;
  interpolation: Interpolation;
}

export interface CameraKeyframe extends Keyframe {
  position: Vec3;
  look_at?: Vec3;
  roll_deg?: number;
  rotation_deg?: Vec3;
  lens_mm?: number;
  focus_distance_m?: number;
}

export interface CameraSpec {
  lens_mm: number;
  sensor_mm: number;
  sensor_fit: "auto" | "horizontal" | "vertical";
  f_stop: number | null;
  focus_distance_m?: number;
  shutter_angle_deg: number;
  clip_near_m: number;
  clip_far_m: number;
  path: CameraKeyframe[];
}

export interface MotionKeyframe extends Keyframe {
  position?: Vec3;
  rotation_deg?: Vec3;
  scale?: Vec3;
}

export interface MotionTrack {
  object?: string;
  node?: string;
  keyframes: MotionKeyframe[];
}

export interface SkySpec {
  type: "sky";
  sun_elevation_deg: number;
  sun_azimuth_deg: number;
}
export interface ColorSpec {
  type: "color";
  color: string;
}
export interface HdriSpec {
  type: "hdri";
  asset: string;
  rotation_deg: number;
}
export type WorldSpec = (SkySpec | ColorSpec | HdriSpec) & { strength: number };

export interface PrimitiveFallback {
  type: "primitive";
  shape: ShapeName;
  size: Vec3;
  color: string;
}

interface AssetBase {
  id: string;
  uri: string;
}
export type AssetSpec = AssetBase &
  (
    | { type: "hdri"; fallback: SkySpec | ColorSpec }
    | { type: "texture"; fallback: ColorSpec }
    | { type: "model"; fallback: PrimitiveFallback }
  );

interface LightBase {
  id: string;
  color?: string;
  temperature_k?: number;
}
export type LightSpec = LightBase &
  (
    | {
        type: "sun";
        elevation_deg: number;
        azimuth_deg: number;
        angular_size_deg: number;
        irradiance_w_m2: number;
      }
    | { type: "point"; position: Vec3; power_w: number; radius_m: number }
    | {
        type: "spot";
        position: Vec3;
        look_at: Vec3;
        power_w: number;
        radius_m: number;
        cone_deg: number;
        softness: number;
      }
    | {
        type: "area";
        position: Vec3;
        look_at: Vec3;
        power_w: number;
        width_m: number;
        height_m: number;
      }
  );

export interface MaterialSpec {
  color: string;
  roughness: number;
  metallic: number;
  color_texture?: string;
  roughness_texture?: string;
  normal_texture?: string;
}

interface ObjectBase {
  id: string;
  position: Vec3;
  rotation_deg: Vec3;
  scale: Vec3;
}
export type ObjectSpec = ObjectBase &
  (
    | { type: "primitive"; shape: ShapeName; size: Vec3; material: MaterialSpec }
    | { type: "model"; asset: string }
  );

export interface Scene {
  name: string;
  description: string;
  seed: number;
  clip: { width: number; height: number; fps: number; duration_s: number };
  gltf?: { uri: string };
  assets: AssetSpec[];
  world: WorldSpec;
  camera: CameraSpec;
  lights: LightSpec[];
  objects: ObjectSpec[];
  motion: MotionTrack[];
  post: Record<string, number>;
}

/** The scene cannot be shown. `issues` holds everything that was found. */
export class SceneError extends Error {
  constructor(
    message: string,
    readonly issues: Issue[] = [],
  ) {
    super(message);
    this.name = "SceneError";
  }
}

/** Number of frames: duration x fps, halves rounded up, at least 1. Frame n shows time n / fps. */
export function frameCount(scene: Scene): number {
  return Math.max(1, Math.floor(scene.clip.duration_s * scene.clip.fps + 0.5));
}

const EPS = 1e-6;

/** Rules across fields, for a normalised scene. Same rules as `_Checker` in `scene_file.py`. */
function semanticIssues(scene: Scene): Issue[] {
  const issues: Issue[] = [];
  const error = (path: string, message: string) => issues.push({ severity: "error", path, message });
  const warn = (path: string, message: string) =>
    issues.push({ severity: "warning", path, message });

  for (const group of ["assets", "lights", "objects"] as const) {
    const seen = new Set<string>();
    scene[group].forEach(({ id }, n) => {
      if (seen.has(id)) error(`${group}[${n}].id`, `duplicate id "${id}"`);
      seen.add(id);
    });
  }

  const kinds = new Map(scene.assets.map((a) => [a.id, a.type]));
  const used = new Set<string>();
  const ref = (path: string, id: string, kind: string) => {
    used.add(id);
    const found = kinds.get(id);
    if (!found) error(path, `no asset with id "${id}"`);
    else if (found !== kind) error(path, `asset "${id}" is a ${found}, expected ${kind}`);
  };
  if (scene.world.type === "hdri") ref("world.asset", scene.world.asset, "hdri");
  scene.objects.forEach((obj, n) => {
    if (obj.type === "model") ref(`objects[${n}].asset`, obj.asset, "model");
    else {
      for (const key of ["color_texture", "roughness_texture", "normal_texture"] as const) {
        const id = obj.material[key];
        if (id !== undefined) ref(`objects[${n}].material.${key}`, id, "texture");
      }
    }
  });
  scene.assets.forEach(({ id }, n) => {
    if (!used.has(id)) warn(`assets[${n}]`, `asset "${id}" is never used`);
  });

  const times = (path: string, keyframes: Keyframe[]) => {
    let previous = -Infinity;
    keyframes.forEach(({ t }, n) => {
      if (t <= previous) error(`${path}[${n}].t`, "keyframe times must increase");
      if (t > scene.clip.duration_s + EPS) {
        warn(`${path}[${n}].t`, `keyframe is after the end of the clip (${scene.clip.duration_s} s)`);
      }
      previous = t;
    });
  };
  const aim = (path: string, position: Vec3, target: Vec3) => {
    if (Math.hypot(...position.map((p, i) => p - target[i])) < EPS) {
      error(`${path}.look_at`, "must be a different point from position");
    }
  };

  const cam = scene.camera;
  if (cam.clip_near_m >= cam.clip_far_m) {
    error("camera.clip_near_m", "must be smaller than clip_far_m");
  }
  times("camera.path", cam.path);
  const modes = new Set<boolean>();
  cam.path.forEach((key, n) => {
    const path = `camera.path[${n}]`;
    if ((key.look_at === undefined) === (key.rotation_deg === undefined)) {
      error(path, "needs exactly one of look_at or rotation_deg");
      return;
    }
    modes.add(key.look_at !== undefined);
    if (key.look_at) aim(path, key.position, key.look_at);
    else {
      if (key.roll_deg !== undefined) {
        error(`${path}.roll_deg`, "only works with look_at; use rotation_deg");
      }
      const focusKnown = key.focus_distance_m !== undefined || cam.focus_distance_m !== undefined;
      if (cam.f_stop !== null && !focusKnown) {
        error(path, "f_stop with rotation_deg needs a focus_distance_m");
      }
    }
  });
  if (modes.size > 1) {
    error("camera.path", "use look_at or rotation_deg for all keyframes, not both");
  }

  let lit = false;
  scene.lights.forEach((light, n) => {
    const path = `lights[${n}]`;
    if (light.color !== undefined && light.temperature_k !== undefined) {
      error(path, "use color or temperature_k, not both");
    }
    if (light.type === "spot" || light.type === "area") aim(path, light.position, light.look_at);
    lit ||= (light.type === "sun" ? light.irradiance_w_m2 : light.power_w) > 0;
  });
  if (!lit && scene.world.strength === 0) {
    warn("lights", "nothing lights the scene; the render will be black");
  }

  const objects = new Set(scene.objects.map((o) => o.id));
  const moved = new Set<string>();
  scene.motion.forEach((track, n) => {
    const path = `motion[${n}]`;
    if ((track.object === undefined) === (track.node === undefined)) {
      error(path, "needs exactly one of object or node");
    } else {
      const kind = track.object !== undefined ? "object" : "node";
      const target = `${kind} "${track[kind]}"`;
      if (moved.has(target)) error(path, `${target} already has a motion track`);
      moved.add(target);
      if (track.object !== undefined && !objects.has(track.object)) {
        error(`${path}.object`, `no object with id "${track.object}"`);
      }
      if (track.node !== undefined && !scene.gltf) {
        error(`${path}.node`, "the scene has no gltf file");
      }
    }
    times(`${path}.keyframes`, track.keyframes);
    track.keyframes.forEach((key, k) => {
      if (!key.position && !key.rotation_deg && !key.scale) {
        error(`${path}.keyframes[${k}]`, "needs position, rotation_deg or scale");
      }
    });
  });
  return issues;
}

/** Every problem in a parsed scene file, without looking at the files it points to. */
export function validateScene(data: unknown): Issue[] {
  const issues = schemaIssues(data);
  return issues.length ? issues : semanticIssues(normalise(data as Scene));
}

/**
 * Check a parsed scene file and return it with every default filled in, plus the warnings.
 * Throws {@link SceneError} when it has errors.
 */
export function parseScene(data: unknown): { scene: Scene; warnings: Issue[] } {
  const issues = validateScene(data);
  if (issues.some((i) => i.severity === "error")) {
    throw new SceneError("This is not a valid scene file", issues);
  }
  return { scene: normalise(data as Scene), warnings: issues };
}
