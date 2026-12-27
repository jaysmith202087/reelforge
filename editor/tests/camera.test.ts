// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { describe, expect, it } from "vitest";
import { focalFromFov, fovFromFocal, verticalFov } from "../src/camera";

describe("camera conversions", () => {
  it("50mm on full frame is ~39.6 degrees horizontal", () => {
    expect(fovFromFocal(50, 36)).toBeCloseTo(39.598, 2);
  });
  it("round-trips focal length", () => {
    for (const f of [14, 24, 35, 85, 200]) expect(focalFromFov(fovFromFocal(f, 36), 36)).toBeCloseTo(f, 6);
  });
  it("auto fit applies sensor to width for landscape", () => {
    // 16:9, 36mm sensor across width, 35mm lens -> sensor height 20.25mm -> vertical fov ~ 32.27 deg
    expect(verticalFov(35, 16 / 9)).toBeCloseTo(32.27, 1);
  });
  it("auto fit applies sensor to height for portrait", () => {
    expect(verticalFov(35, 9 / 16)).toBeCloseTo(fovFromFocal(35, 36), 6);
  });
  it("rejects bad input", () => {
    expect(() => fovFromFocal(0, 36)).toThrow(RangeError);
    expect(() => verticalFov(35, 0)).toThrow(RangeError);
    expect(() => focalFromFov(180, 36)).toThrow(RangeError);
  });
});
