// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { buildScene, makeLight, primitiveGeometry } from "../src/build";
import { verticalFov } from "../src/camera";
import { SceneError, type Issue, type LightSpec, type ShapeName } from "../src/scene";
import { glb, makeScene, memoryFiles, triangleGltf } from "./helpers";

const LICENCE = { name: "CC0-1.0", source: "test" };
const BOX = { id: "box", type: "primitive", shape: "cube" };

const worldBox = (object: THREE.Object3D) => new THREE.Box3().setFromObject(object, true);

describe("shapes", () => {
  it.each(["plane", "cube", "sphere", "cylinder", "cone"] as ShapeName[])("%s has its size", (name) => {
    const geometry = primitiveGeometry(name, [2, 3, 4]);
    geometry.computeBoundingBox();
    const height = name === "plane" ? 0 : 3;
    const { min, max } = geometry.boundingBox!;
    [-1, -height / 2, -2].forEach((v, i) => expect(min.getComponent(i)).toBeCloseTo(v, 6));
    [1, height / 2, 2].forEach((v, i) => expect(max.getComponent(i)).toBeCloseTo(v, 6));
  });

  it("a plane faces up", () => {
    const normal = primitiveGeometry("plane", [1, 1, 1]).getAttribute("normal");
    expect(normal.getY(0)).toBeCloseTo(1);
  });
});

describe("lights", () => {
  const light = (spec: object) => makeLight({ id: "l", position: [0, 2, 0], ...spec } as LightSpec);

  it("use physical amounts", () => {
    const sun = { type: "sun", elevation_deg: 90, azimuth_deg: 0, irradiance_w_m2: 3 };
    expect(light(sun).intensity).toBe(3);
    expect(light({ type: "point", power_w: 4 * Math.PI }).intensity).toBeCloseTo(1);
    const area = { type: "area", look_at: [0, 0, 0], power_w: Math.PI * 6, width_m: 2, height_m: 3 };
    expect(light(area).intensity).toBeCloseTo(1);
  });

  it("aim at their target", () => {
    const area = light({ type: "area", look_at: [0, 2, 5], power_w: 1, width_m: 1, height_m: 1 });
    const ahead = new THREE.Vector3(0, 0, -1).applyQuaternion(area.quaternion);
    expect(ahead.z).toBeCloseTo(1);
    const spec = { type: "spot", look_at: [1, 0, 0], power_w: 1, cone_deg: 60, softness: 0.5 };
    const spot = light(spec) as THREE.SpotLight;
    expect(spot.angle).toBeCloseTo(Math.PI / 6);
    expect(spot.target.position.toArray()).toEqual([1, 0, 0]);
  });

  it("only the strongest few cast shadows, the sun first", async () => {
    const point = (n: number) => ({ id: `p${n}`, type: "point", position: [n, 2, 0], power_w: n });
    const lights = [...[1, 2, 3, 4, 5, 6].map(point), { id: "s", type: "sun" }];
    const { scene } = await buildScene(makeScene({ lights }), memoryFiles());
    const found = scene.children.filter((o) => o instanceof THREE.Light && o.castShadow);
    const kinds = found.map((l) => (l instanceof THREE.DirectionalLight ? "sun" : l.position.x));
    expect(kinds).toEqual([4, 5, 6, "sun"]);
  });
});

describe("camera", () => {
  it("has the lens, path and clip shape of the scene", async () => {
    const path = [
      { t: 0, position: [0, 1, 5], look_at: [0, 1, 0], interpolation: "linear" },
      { t: 2, position: [4, 1, 5], look_at: [4, 1, 0], lens_mm: 70 },
    ];
    const spec = makeScene({
      clip: { width: 200, height: 400, duration_s: 2 },
      camera: { path, lens_mm: 50, sensor_mm: 24, sensor_fit: "horizontal", clip_far_m: 77 },
    });
    const { camera, setTime } = await buildScene(spec, memoryFiles());
    setTime(1);
    expect(camera.position.toArray()).toEqual([2, 1, 5]);
    expect(camera.fov).toBeCloseTo(verticalFov(60, 0.5, 24, "horizontal"), 9);
    expect([camera.aspect, camera.near, camera.far]).toEqual([0.5, 0.05, 77]);
    // The look_at point is in the middle of the picture, and a point to its right is right.
    const middle = new THREE.Vector3(2, 1, 0).project(camera);
    expect(middle.x).toBeCloseTo(0);
    expect(middle.y).toBeCloseTo(0);
    expect(new THREE.Vector3(2.5, 1, 0).project(camera).x).toBeGreaterThan(0);
  });

  it("is refused when it runs into its look_at point between keyframes", async () => {
    const path = [
      { t: 0, position: [0, 0, 5], look_at: [0, 0, 0], interpolation: "linear" },
      { t: 2, position: [0, 0, -5], look_at: [0, 0, 0] },
    ];
    await expect(buildScene(makeScene({ camera: { path } }), memoryFiles())).rejects.toThrow("1.000 s");
  });
});

describe("objects", () => {
  it("move only on the channels that have keyframes, and go back when scrubbed back", async () => {
    const box = { ...BOX, position: [1, 2, 3], scale: [1, 2, 1] };
    const keyframes = [
      { t: 0, rotation_deg: [0, 0, 0] },
      { t: 2, rotation_deg: [0, 720, 0] },
    ];
    const spec = makeScene({ objects: [box], motion: [{ object: "box", keyframes }] });
    const { scene, setTime } = await buildScene(spec, memoryFiles());
    const mesh = scene.getObjectByName("box")!;
    setTime(1.5);
    expect(mesh.rotation.y).toBeCloseTo(3 * Math.PI);
    setTime(0);
    expect(mesh.rotation.y).toBe(0);
    expect(mesh.position.toArray()).toEqual([1, 2, 3]);
    expect(mesh.scale.toArray()).toEqual([1, 2, 1]);
  });

  it("use fallbacks for missing assets and say so once per asset", async () => {
    const asset = (id: string, type: string, fallback: object) => ({
      ...{ id, type, uri: `${id}.bin`, licence: LICENCE, fallback },
    });
    const spec = makeScene({
      assets: [
        asset("red", "texture", { type: "color", color: "#ff0000" }),
        asset("grey", "texture", { type: "color", color: "#003300" }),
        asset("tree", "model", { type: "primitive", shape: "cone", size: [1, 4, 1] }),
        asset("air", "hdri", { type: "color", color: "#ffffff" }),
      ],
      world: { type: "hdri", asset: "air", strength: 2, rotation_deg: 90 },
      objects: [
        { ...BOX, material: { color_texture: "red", roughness_texture: "grey" } },
        { id: "t1", type: "model", asset: "tree", position: [0, 1, 0] },
        { id: "t2", type: "model", asset: "tree", position: [5, 0, 0] },
      ],
    });
    const warnings: Issue[] = [];
    const { scene } = await buildScene(spec, memoryFiles(), warnings);
    const material = (scene.getObjectByName("box") as THREE.Mesh).material as THREE.MeshStandardMaterial;
    expect(material.color.getHexString()).toBe("ff0000");
    expect(material.roughness).toBeCloseTo(0.2);
    // The stand-in stands on the object's position.
    expect(worldBox(scene.getObjectByName("t1")!).min.y).toBeCloseTo(1);
    expect(worldBox(scene.getObjectByName("t1")!).max.y).toBeCloseTo(5);
    expect(scene.environmentIntensity).toBe(2);
    expect(scene.backgroundRotation.y).toBe(0); // only an HDRI image is turned
    expect(warnings.map((w) => w.path)).toEqual(["asset red", "asset grey", "asset tree", "asset air"]);
  });
});

describe("glTF", () => {
  const nodes = () => [
    { name: "a.b c", mesh: 0, translation: [3, 0, 0], camera: 0, children: [1] },
    { name: "child", mesh: 0, translation: [0, 1, 0] },
  ];
  const inside = {
    scenes: [{ nodes: [0] }],
    cameras: [{ type: "perspective", perspective: { yfov: 1, znear: 0.1 } }],
  };
  const spin = [{ t: 0, rotation_deg: [0, 90, 0] }];

  it("is read with its linked files, without its cameras, and its nodes move", async () => {
    const { doc, data } = triangleGltf(nodes(), inside);
    const files = memoryFiles({ "sub/x.gltf": JSON.stringify(doc), "sub/tri angle.bin": data });
    const motion = [{ node: "a.b c", keyframes: spin }];
    const { scene } = await buildScene(makeScene({ gltf: { uri: "sub/x.gltf" }, motion }), files);
    const cameras: THREE.Object3D[] = [];
    scene.traverse((o) => o instanceof THREE.Camera && cameras.push(o));
    expect(cameras).toEqual([]);
    const box = worldBox(scene); // turned left: its +X edge now points to -Z
    expect(box.min.toArray().map((v) => +v.toFixed(5))).toEqual([3, 0, -1]);
    expect(box.max.toArray().map((v) => +v.toFixed(5))).toEqual([3, 3, 0]);
  });

  it("works as .glb, for a model that is used twice", async () => {
    const { doc, data } = triangleGltf(nodes(), inside);
    const fallback = { type: "primitive", shape: "cube" };
    const spec = makeScene({
      assets: [{ id: "m", type: "model", uri: "m.glb", licence: LICENCE, fallback }],
      objects: [0, 10].map((x) => ({ id: `m${x}`, type: "model", asset: "m", position: [x, 0, 0] })),
    });
    const warnings: Issue[] = [];
    const { scene } = await buildScene(spec, memoryFiles({ "m.glb": glb(doc, data) }), warnings);
    expect(warnings).toEqual([]);
    expect(worldBox(scene.getObjectByName("m0")!).min.x).toBeCloseTo(3);
    expect(worldBox(scene.getObjectByName("m10")!).min.x).toBeCloseTo(13);
  });

  it("without scenes shows every node", async () => {
    const { doc, data } = triangleGltf(nodes(), { scenes: undefined, scene: undefined });
    const files = memoryFiles({ "x.gltf": JSON.stringify(doc), "tri angle.bin": data });
    const { scene } = await buildScene(makeScene({ gltf: { uri: "x.gltf" } }), files);
    expect(worldBox(scene).max.y).toBeCloseTo(3);
  });

  it("problems are errors that name the field", async () => {
    const { doc, data } = triangleGltf([{ name: "n", mesh: 0 }, { name: "n" }]);
    const files = memoryFiles({
      "x.gltf": JSON.stringify(doc),
      "tri angle.bin": data,
      "damaged.glb": glb(triangleGltf([{}]).doc, data).slice(0, -4),
      "links.gltf": JSON.stringify({ ...doc, buffers: [{ uri: "../secret.bin", byteLength: 1 }] }),
      "old.gltf": '{"asset": {"version": "1.0"}}',
    });
    const paths = async (uri: string, motion: object[] = []) => {
      const error = await buildScene(makeScene({ gltf: { uri }, motion }), files).catch((e) => e);
      expect(error).toBeInstanceOf(SceneError);
      return (error as SceneError).issues.map((i) => `${i.path} ${i.message}`).join();
    };
    expect(await paths("none.gltf")).toMatch("gltf.uri none.gltf: file not found");
    expect(await paths("damaged.glb")).toMatch("truncated");
    expect(await paths("links.gltf")).toMatch("'..'");
    expect(await paths("old.gltf")).toMatch("not a glTF 2.0 file");
    expect(await paths("x.gltf", [{ node: "n", keyframes: spin }])).toMatch("motion[0].node 2 nodes");
    expect(await paths("x.gltf", [{ node: "z", keyframes: spin }])).toMatch("no nodes");
  });
});
