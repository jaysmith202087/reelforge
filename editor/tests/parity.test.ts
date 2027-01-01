// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { Matrix4 } from "three";
import { describe, expect, it } from "vitest";
import { splitUri } from "../src/files";
import {
  cameraState,
  channelKeyframes,
  directionToSun,
  kelvinToLinear,
  sampleChannels,
  toEuler,
} from "../src/motion";
import { frameCount, parseScene, SceneError, validateScene } from "../src/scene";
import { normalise, schemaIssues } from "../src/schema";
import { parity, readJson } from "./helpers";

const places = (scene: unknown) =>
  [...new Set(validateScene(scene).map((i) => `${i.severity} ${i.path}`))].sort();

function expectClose(actual: readonly number[], expected: number[], digits = 9) {
  expect(actual).toHaveLength(expected.length);
  expected.forEach((value, i) => expect(actual[i]).toBeCloseTo(value, digits));
}

/** The upper left 3x3 of a matrix, row by row, as the Python side stores it. */
const rows = (m: Matrix4) => [0, 4, 8, 1, 5, 9, 2, 6, 10].map((i) => m.elements[i]);

describe("same results as the Python side", () => {
  it.each<any>(parity.valid)("valid scene: $name", (c) => {
    expect(places(c.scene)).toEqual(c.issues);
    const { scene } = parseScene(c.scene);
    expect(scene).toEqual(c.normalised);
    expect(frameCount(scene)).toBe(c.frames);
    for (const sample of c.camera) {
      const state = cameraState(scene.camera, sample.t);
      expectClose(state.position, sample.position);
      expectClose(rows(state.rotation), sample.rotation.flat());
      expect(state.lensMm).toBeCloseTo(sample.lens_mm, 9);
      if (sample.focus_m === null) expect(state.focusM).toBeNull();
      else expect(state.focusM).toBeCloseTo(sample.focus_m, 9);
    }
  });

  it.each<any>(parity.invalid)("invalid scene: $name", (c) => {
    expect(places(c.scene)).toEqual(c.issues);
    expect(() => parseScene(c.scene)).toThrow(SceneError);
  });

  it("motion channels", () => {
    const channels = channelKeyframes(parity.motion.keyframes);
    for (const { t, ...expected } of parity.motion.samples) {
      const actual = sampleChannels(channels, t) as Record<string, number[]>;
      expect(Object.keys(actual).sort()).toEqual(Object.keys(expected).sort());
      for (const name of Object.keys(expected)) expectClose(actual[name], expected[name]);
    }
  });

  it("rotations, sun directions and light colours", () => {
    for (const { rotation_deg, matrix } of parity.euler) {
      expectClose(rows(new Matrix4().makeRotationFromEuler(toEuler(rotation_deg))), matrix.flat());
    }
    for (const { elevation_deg, azimuth_deg, direction } of parity.sun) {
      expectClose(directionToSun(elevation_deg, azimuth_deg), direction);
    }
    for (const { k, rgb } of parity.kelvin) expectClose(kelvinToLinear(k).toArray(), rgb, 6);
  });

  it.each<any>(parity.uris)("uri $uri", (u) => {
    if (u.ok) expect(() => splitUri(u.uri)).not.toThrow();
    else expect(() => splitUri(u.uri)).toThrow();
  });
});

describe("reading scenes", () => {
  it.each(["courtyard", "minimal"])("accepts the example %s", (name) => {
    const { scene, warnings } = parseScene(readJson(`examples/scenes/${name}.scene.json`));
    expect(warnings).toEqual([]);
    expect(scene.camera.sensor_mm).toBe(36);
  });

  it("does not change its input or share defaults", () => {
    const input = structuredClone(parity.valid[0].scene);
    const first = normalise(input) as any;
    expect(input).toEqual(parity.valid[0].scene);
    first.assets.push(1);
    expect((normalise(input) as any).assets).toEqual([]);
  });

  it("names the problem", () => {
    const scene = { ...parity.valid[0].scene, lights: [{ id: "a", type: "sun", elevation_deg: 91 }] };
    expect(schemaIssues(scene)).toEqual([
      { severity: "error", path: "lights[0].elevation_deg", message: "must be at most 90" },
    ]);
  });

  it("refuses infinite numbers", () => {
    const scene = { ...parity.valid[0].scene, clip: { duration_s: 1, fps: Infinity } };
    expect(schemaIssues(scene).map((i) => i.path)).toEqual(["clip.fps"]);
  });
});
