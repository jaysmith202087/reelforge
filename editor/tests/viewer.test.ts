// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { describe, expect, it } from "vitest";
import { buildPlaceholderScene, createCamera } from "../src/viewer";
import { verticalFov } from "../src/camera";

describe("placeholder scene", () => {
  it("has ground, cube and sun", () => {
    const s = buildPlaceholderScene();
    for (const n of ["ground", "test_cube", "sun"]) expect(s.getObjectByName(n)).toBeTruthy();
  });
  it("camera uses physical lens FOV", () => {
    const cam = createCamera(16 / 9, { focalMm: 50 });
    expect(cam.fov).toBeCloseTo(verticalFov(50, 16 / 9), 6);
    expect(cam.aspect).toBeCloseTo(16 / 9);
  });
});
