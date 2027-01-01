// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * The clear sky of the preview. It is drawn from colours measured in Blender's own sky
 * (`scripts/make_sky_table.py`), so the preview gets the same light as the render.
 */
import {
  DataTexture,
  EquirectangularReflectionMapping,
  FloatType,
  LinearFilter,
  RepeatWrapping,
  RGBAFormat,
} from "three";
import table from "./sky-table.json";

const { sun_elevations: SUNS, elevations: ELEVATIONS, azimuths: AZIMUTHS } = table;
/** Blending happens between logarithms: brightness falls off around the sun like a bell curve. */
const LOG_RGB = table.rgb.map((c) => Math.log(Math.max(c, 1e-9)));

/** Position of `x` in an increasing list: index of the entry below, and the share of the next. */
function locate(list: number[], x: number): [number, number] {
  const last = list.length - 1;
  if (x <= list[0]) return [0, 0];
  if (x >= list[last]) return [last - 1, 1];
  let i = 0;
  while (list[i + 1] <= x) i++;
  return [i, (x - list[i]) / (list[i + 1] - list[i])];
}

/** Add the logarithm of one measured sky, times `weight`, to `out`. */
function addSky(out: number[], sun: number, elevation: number, azimuth: number, weight: number) {
  if (weight === 0) return;
  const [e, ue] = locate(ELEVATIONS, elevation);
  const [a, ua] = locate(AZIMUTHS, azimuth);
  for (const [de, we] of [[0, 1 - ue], [1, ue]]) {
    for (const [da, wa] of [[0, 1 - ua], [1, ua]]) {
      const at = 3 * ((sun * ELEVATIONS.length + e + de) * AZIMUTHS.length + a + da);
      for (let c = 0; c < 3; c++) out[c] += weight * we * wa * LOG_RGB[at + c];
    }
  }
}

/** Stretch heights above the horizon so that height `from` lands on `to`. */
function stretch(elevation: number, from: number, to: number): number {
  if (elevation <= 0 || from <= 0 || to <= 0) return elevation;
  if (elevation <= from) return (elevation * to) / from;
  return from >= 90 ? 90 : to + ((elevation - from) * (90 - to)) / (90 - from);
}

/**
 * Linear colour of the sky at strength 1. `azimuthFromSun` may be any angle in degrees.
 * Between two measured sun heights both skies are stretched to put their glow at this sun.
 */
export function skyColor(
  sunElevation: number,
  elevation: number,
  azimuthFromSun: number,
): [number, number, number] {
  const around = Math.abs(((((azimuthFromSun + 180) % 360) + 360) % 360) - 180);
  const [s, us] = locate(SUNS, sunElevation);
  const out: [number, number, number] = [0, 0, 0];
  const at = (n: number) => (SUNS[s] >= 3 ? stretch(elevation, sunElevation, SUNS[n]) : elevation);
  addSky(out, s, at(s), around, 1 - us);
  addSky(out, s + 1, at(s + 1), around, us);
  for (let c = 0; c < 3; c++) out[c] = Math.exp(out[c]);
  return out;
}

const WIDTH = 512;
const HEIGHT = 512; // square, because the sky changes fastest near the horizon

/** The sky as a 360 degree image, in the layout Three.js uses for equirectangular maps. */
export function skyTexture(sunElevation: number, sunAzimuth: number): DataTexture {
  const data = new Float32Array(WIDTH * HEIGHT * 4);
  for (let y = 0; y < HEIGHT; y++) {
    const elevation = ((y + 0.5) / HEIGHT - 0.5) * 180;
    for (let x = 0; x < WIDTH; x++) {
      // The middle of the image faces +X, which is azimuth 90.
      const azimuth = ((x + 0.5) / WIDTH - 0.5) * 360 + 90;
      data.set([...skyColor(sunElevation, elevation, azimuth - sunAzimuth), 1], 4 * (y * WIDTH + x));
    }
  }
  const texture = new DataTexture(data, WIDTH, HEIGHT, RGBAFormat, FloatType);
  texture.mapping = EquirectangularReflectionMapping;
  texture.magFilter = texture.minFilter = LinearFilter;
  texture.wrapS = RepeatWrapping;
  texture.needsUpdate = true;
  return texture;
}
