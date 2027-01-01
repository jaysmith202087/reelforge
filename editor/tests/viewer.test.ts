// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { afterEach, describe, expect, it, vi } from "vitest";
import { linkedUri, pickedScenes, ServedScene } from "../src/files";
import { Playback } from "../src/playback";
import { skyColor, skyTexture } from "../src/sky";
import { fitInside } from "../src/viewer";

describe("playback", () => {
  it("follows the clock, skips frames when drawing is slow, and loops", () => {
    const p = new Playback(48, 24);
    p.play(1000);
    expect(p.tick(1001)).toBe(false);
    expect(p.tick(1500)).toBe(true);
    expect(p.frame).toBe(12);
    p.tick(2990);
    expect(p.frame).toBe(47);
    p.tick(3000);
    expect(p.frame).toBe(0);
  });

  it("shows each frame once when called at the frame rate", () => {
    const p = new Playback(1000, 30);
    p.play(0);
    for (let n = 1; n < 1000; n++) {
      expect(p.tick((n * 1000) / 30)).toBe(true);
      expect(p.frame).toBe(n);
    }
  });

  it("continues from where it was paused or moved to", () => {
    const p = new Playback(100, 10);
    p.seek(30, 0);
    p.play(5000);
    p.tick(6000);
    expect(p.frame).toBe(40);
    p.pause();
    expect(p.tick(9000)).toBe(false);
    p.play(20000);
    p.seek(5, 20000);
    p.tick(20100);
    expect(p.frame).toBe(6);
  });

  it("stays inside the clip", () => {
    const p = new Playback(10, 24);
    p.seek(99, 0);
    expect(p.frame).toBe(9);
    p.seek(-4, 0);
    expect(p.frame).toBe(0);
    p.seek(NaN, 0);
    expect(p.frame).toBe(0);
    const still = new Playback(1, 24);
    still.play(0);
    expect(still.playing).toBe(false);
  });
});

it("the picture fits its box and keeps its shape", () => {
  expect(fitInside(1000, 1000, 2)).toEqual([1000, 500]);
  expect(fitInside(1000, 300, 2)).toEqual([600, 300]);
  expect(fitInside(0, 0, 2)).toEqual([1, 1]);
});

describe("sky", () => {
  const sum = (c: number[]) => c[0] + c[1] + c[2];

  it("glows around the sun, also between measured sun heights", () => {
    for (const sun of [15, 21, 36, 55]) {
      const at = (elevation: number) => sum(skyColor(sun, elevation, 0));
      expect(at(sun)).toBeGreaterThan(at(sun + 15));
      expect(at(sun)).toBeGreaterThan(2 * sum(skyColor(sun, sun, 120)));
    }
  });

  it("is the same on both sides of the sun and all the way round", () => {
    expect(skyColor(20, 10, -40)).toEqual(skyColor(20, 10, 40));
    expect(skyColor(20, 10, 320)[0]).toBeCloseTo(skyColor(20, 10, 40)[0], 9);
  });

  it("is dark below the horizon and at night", () => {
    expect(sum(skyColor(45, -45, 0))).toBeLessThan(0.05);
    expect(sum(skyColor(-90, 45, 0))).toBeLessThan(0.01);
  });

  it("puts the sun's side where the scene format says", () => {
    const texture = skyTexture(10, 180); // azimuth 180 is +Z, three quarters across
    const { width, height } = texture.image;
    const row = Math.floor((0.5 + 10 / 180) * height);
    const data = texture.image.data as Float32Array;
    const column = [...Array(width).keys()].reduce((best, x) =>
      data[4 * (row * width + x)] > data[4 * (row * width + best)] ? x : best,
    );
    expect(column / width).toBeCloseTo(0.75, 1);
  });
});

describe("scene files", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("glTF links are relative to the glTF", () => {
    expect(linkedUri("a/b.gltf", "c%20d.bin")).toBe("a/c d.bin");
    expect(linkedUri("b.gltf", "c.bin")).toBe("c.bin");
    expect(linkedUri("cache:b.gltf", "c.bin")).toBe("cache:c.bin");
    expect(linkedUri("cache:x/b.gltf", "t/c.bin")).toBe("cache:x/t/c.bin");
    for (const bad of ["../c.bin", "%2e%2e/c.bin", "/c.bin", "http://x/c.bin", "cache:c.bin"]) {
      expect(() => linkedUri("a/b.gltf", bad)).toThrow();
    }
  });

  it("served files are looked up next to the scene, or in the cache", async () => {
    const answers: Record<string, Response> = {
      "/scenes/s/a%20b.glb": new Response(),
      "/cache/x.hdr": new Response(),
      "/scenes/s/page.glb": new Response("", { headers: { "content-type": "text/html" } }),
      "/scenes/s/broken.glb": new Response("", { status: 500 }),
    };
    vi.stubGlobal("fetch", async (url: string) => answers[url] ?? new Response("", { status: 404 }));
    const files = new ServedScene("s/one.scene.json");
    expect(await files.find("a b.glb")).toBe("/scenes/s/a%20b.glb");
    expect(await files.find("cache:x.hdr")).toBe("/cache/x.hdr");
    expect(await files.find("none.glb")).toBeNull();
    expect(await files.find("page.glb")).toBeNull();
    await expect(files.find("broken.glb")).rejects.toThrow("500");
    await expect(files.find("../x.glb")).rejects.toThrow("'..'");
  });

  it("a picked folder offers its scenes and their files", async () => {
    const file = (path: string, text = "") =>
      Object.assign(new File([text], path.split("/").pop()!), { webkitRelativePath: path });
    const scenes = pickedScenes([
      file("top/b.scene.json", "{}"),
      file("top/sub/a.scene.json", '{"name": "A"}'),
      file("top/sub/m.glb", "m"),
      file("top/notes.json"),
    ]);
    expect(scenes.map((s) => s.label)).toEqual(["top/b.scene.json", "top/sub/a.scene.json"]);
    expect(await scenes[1].readScene()).toEqual({ name: "A" });
    const url = await scenes[1].find("m.glb");
    expect(await (await fetch(url!)).text()).toBe("m");
    expect(await scenes[0].find("m.glb")).toBeNull();
    expect(await scenes[0].find("sub/m.glb")).not.toBeNull();
    scenes[1].dispose();
    await expect(fetch(url!)).rejects.toThrow();
  });
});
