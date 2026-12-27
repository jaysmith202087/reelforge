// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * Physical camera helpers shared by the editor preview. Blender describes a camera by
 * focal length (mm) and sensor width (mm, "auto" fit); Three.js wants a vertical FOV in
 * degrees. These conversions keep both renderers framing the same shot.
 */

export const DEFAULT_SENSOR_WIDTH_MM = 36;

export type SensorFit = "auto" | "horizontal" | "vertical";

/** Field of view (degrees) across a sensor dimension for a given focal length. */
export function fovFromFocal(focalMm: number, sensorMm: number): number {
  if (!(focalMm > 0) || !(sensorMm > 0)) throw new RangeError("focal and sensor must be > 0");
  return (2 * Math.atan(sensorMm / (2 * focalMm)) * 180) / Math.PI;
}

/** Inverse of fovFromFocal. */
export function focalFromFov(fovDeg: number, sensorMm: number): number {
  if (!(fovDeg > 0 && fovDeg < 180)) throw new RangeError("fov must be in (0, 180)");
  return sensorMm / (2 * Math.tan((fovDeg * Math.PI) / 360));
}

/**
 * Vertical FOV for a Three.js PerspectiveCamera, matching Blender's sensor-fit rules:
 * with "auto" the sensor size applies to the larger image dimension.
 */
export function verticalFov(
  focalMm: number,
  aspect: number,
  sensorMm: number = DEFAULT_SENSOR_WIDTH_MM,
  fit: SensorFit = "auto",
): number {
  if (!(aspect > 0)) throw new RangeError("aspect must be > 0");
  const horizontal = fit === "horizontal" || (fit === "auto" && aspect >= 1);
  if (!horizontal) return fovFromFocal(focalMm, sensorMm);
  const hFov = (fovFromFocal(focalMm, sensorMm) * Math.PI) / 180;
  return (2 * Math.atan(Math.tan(hFov / 2) / aspect) * 180) / Math.PI;
}
