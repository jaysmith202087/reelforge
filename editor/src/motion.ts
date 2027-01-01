// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * Keyframes, aiming and light colours. Port of `reelforge/blender_scripts/rf_math.py`, in scene
 * axes, which are also Three.js axes. `tests/fixtures/viewer-parity.json` holds results from the
 * Python version, and the tests check that both agree.
 */
import { Color, Euler, MathUtils, Matrix4, Vector3 } from "three";
import type { CameraSpec, Keyframe, MotionKeyframe, Vec3 } from "./scene";

/** A frame this close to a keyframe (seconds) counts as being on it. */
const TIME_EPS = 1e-6;

/** The keyframes around time `t`, and how far to go from `a` to `b` with easing included. */
export function segment<K extends Keyframe>(keyframes: K[], t: number): { a: K; b: K; u: number } {
  let n = 0;
  while (n < keyframes.length && keyframes[n].t <= t + TIME_EPS) n++;
  if (n === 0 || n === keyframes.length) {
    const key = keyframes[Math.max(0, n - 1)];
    return { a: key, b: key, u: 0 };
  }
  const a = keyframes[n - 1];
  const b = keyframes[n];
  let u = MathUtils.clamp((t - a.t) / (b.t - a.t), 0, 1);
  if (a.interpolation === "ease") u = u * u * (3 - 2 * u);
  else if (a.interpolation === "hold") u = 0;
  return { a, b, u };
}

/** Exact at both ends and when the values are equal. */
const lerp = (a: number, b: number, u: number) => (a === b ? a : a * (1 - u) + b * u);

const lerp3 = (a: Vec3, b: Vec3, u: number): Vec3 => [
  lerp(a[0], b[0], u),
  lerp(a[1], b[1], u),
  lerp(a[2], b[2], u),
];

export type Channel = "position" | "rotation_deg" | "scale";
export type Channels = Partial<Record<Channel, MotionKeyframe[]>>;

/** For each channel that is set at all, the keyframes that set it. */
export function channelKeyframes(keyframes: MotionKeyframe[]): Channels {
  const out: Channels = {};
  for (const channel of ["position", "rotation_deg", "scale"] as const) {
    const keys = keyframes.filter((k) => k[channel]);
    if (keys.length) out[channel] = keys;
  }
  return out;
}

/** Value of each channel at time `t`. */
export function sampleChannels(channels: Channels, t: number): Partial<Record<Channel, Vec3>> {
  const out: Partial<Record<Channel, Vec3>> = {};
  for (const [channel, keys] of Object.entries(channels) as [Channel, MotionKeyframe[]][]) {
    const { a, b, u } = segment(keys, t);
    out[channel] = lerp3(a[channel]!, b[channel]!, u);
  }
  return out;
}

/** `rotation_deg` as a Three.js Euler: the matrix Rx * Ry * Rz. */
export function toEuler(rotationDeg: Vec3, target = new Euler()): Euler {
  const [x, y, z] = rotationDeg.map(MathUtils.degToRad);
  return target.set(x, y, z, "XYZ");
}

/** Rotation of a camera or light at `position` that looks along -Z at `target`. */
export function lookAtMatrix(position: Vec3, target: Vec3, rollDeg = 0): Matrix4 {
  const back = new Vector3(...position).sub(new Vector3(...target)).normalize();
  const right = new Vector3(0, 1, 0).cross(back);
  if (right.length() < 1e-6) right.set(0, 0, -1).cross(back); // straight up or down
  right.normalize();
  const up = back.clone().cross(right);
  const roll = new Matrix4().makeRotationZ(MathUtils.degToRad(rollDeg));
  return new Matrix4().makeBasis(right, up, back).multiply(roll);
}

export interface CameraState {
  position: Vec3;
  rotation: Matrix4;
  lensMm: number;
  /** Null when the file gives neither a focus distance nor a look_at point. */
  focusM: number | null;
}

export function cameraState(camera: CameraSpec, t: number): CameraState {
  const { a, b, u } = segment(camera.path, t);
  const position = lerp3(a.position, b.position, u);
  let rotation: Matrix4;
  let toTarget: number | null = null;
  if (a.look_at && b.look_at) {
    const target = lerp3(a.look_at, b.look_at, u);
    toTarget = new Vector3(...position).distanceTo(new Vector3(...target));
    if (toTarget < 1e-6) {
      throw new Error(`the camera reaches its look_at point at ${t.toFixed(3)} s`);
    }
    rotation = lookAtMatrix(position, target, lerp(a.roll_deg ?? 0, b.roll_deg ?? 0, u));
  } else {
    const euler = toEuler(lerp3(a.rotation_deg!, b.rotation_deg!, u));
    rotation = new Matrix4().makeRotationFromEuler(euler);
  }
  // A keyframe without its own distance stays on the look_at point.
  const near = a.focus_distance_m ?? camera.focus_distance_m ?? toTarget;
  const far = b.focus_distance_m ?? camera.focus_distance_m ?? toTarget;
  return {
    position,
    rotation,
    lensMm: lerp(a.lens_mm ?? camera.lens_mm, b.lens_mm ?? camera.lens_mm, u),
    focusM: near === null || far === null ? null : lerp(near, far, u),
  };
}

export function directionToSun(elevationDeg: number, azimuthDeg: number): Vec3 {
  const el = MathUtils.degToRad(elevationDeg);
  const az = MathUtils.degToRad(azimuthDeg);
  return [Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)];
}

// --- colour ------------------------------------------------------------------------------

const lobe = (x: number, mean: number, below: number, above: number) =>
  Math.exp(-0.5 * ((x - mean) / (x < mean ? below : above)) ** 2);

/** CIE 1931 observer, analytic fit from Wyman, Sloan and Shirley (JCGT 2013). */
const cieXyz = (nm: number): Vec3 => [
  1.056 * lobe(nm, 599.8, 37.9, 31.0) +
    0.362 * lobe(nm, 442.0, 16.0, 26.7) -
    0.065 * lobe(nm, 501.1, 20.4, 26.2),
  0.821 * lobe(nm, 568.8, 46.9, 40.5) + 0.286 * lobe(nm, 530.9, 16.3, 31.1),
  1.217 * lobe(nm, 437.0, 11.8, 36.0) + 0.681 * lobe(nm, 459.0, 26.0, 13.8),
];

/** Linear Rec. 709 colour of a black body, scaled to luminance 1. */
export function kelvinToLinear(kelvin: number): Color {
  let [x, y, z] = [0, 0, 0];
  for (let nm = 380; nm <= 780; nm += 5) {
    const power = nm ** -5 / Math.expm1(1.438777e7 / (nm * kelvin)); // Planck's law
    const [cx, cy, cz] = cieXyz(nm);
    x += power * cx;
    y += power * cy;
    z += power * cz;
  }
  const r = Math.max(0, 3.2404542 * x - 1.5371385 * y - 0.4985314 * z);
  const g = Math.max(0, -0.969266 * x + 1.8760108 * y + 0.041556 * z);
  const b = Math.max(0, 0.0556434 * x - 0.2040259 * y + 1.0572252 * z);
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return new Color(r / luminance, g / luminance, b / luminance);
}
