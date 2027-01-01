// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { readFileSync } from "node:fs";
import type { SceneFiles } from "../src/files";
import { parseScene, type Scene } from "../src/scene";

// Three.js's file loader reports progress with this browser class, which Node does not have.
globalThis.ProgressEvent ??= class extends Event {} as unknown as typeof ProgressEvent;

const read = (path: string) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

export const readJson = (path: string) => JSON.parse(read(path));

/** Results from the Python side; see `scripts/make_parity_fixture.py`. */
export const parity = readJson("tests/fixtures/viewer-parity.json");

/** A scene with defaults filled in: the smallest valid one plus `parts`. */
export function makeScene(parts: Record<string, unknown> = {}): Scene {
  const camera = { path: [{ t: 0, position: [0, 1, 5], look_at: [0, 0, 0] }] };
  const base = { format: "reelforge-scene", version: 0, clip: { duration_s: 2 }, camera };
  return parseScene({ ...base, ...parts }).scene;
}

/** Scene files kept in memory; everything else is missing. */
export function memoryFiles(files: Record<string, string | Uint8Array> = {}): SceneFiles {
  return {
    label: "test.scene.json",
    readScene: async () => ({}),
    find: async (uri) =>
      uri in files
        ? `data:application/octet-stream;base64,${Buffer.from(files[uri]).toString("base64")}`
        : null,
    dispose: () => {},
  };
}

/** A glTF with one triangle as mesh 0, like `tests/gltf_files.py`. */
export function triangleGltf(nodes: object[], extra: object = {}) {
  const points = new Float32Array([0, 0, 0, 1, 0, 0, 0, 2, 0]);
  const data = new Uint8Array(points.buffer);
  const doc: Record<string, any> = {
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ nodes: nodes.map((_, i) => i) }],
    nodes,
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [0, 0, 0], max: [1, 2, 0] },
    ],
    bufferViews: [{ buffer: 0, byteLength: 36 }],
    buffers: [{ uri: "tri%20angle.bin", byteLength: 36 }],
    ...extra,
  };
  return { doc, data };
}

export function glb(doc: Record<string, any>, data: Uint8Array): Uint8Array {
  delete doc.buffers[0].uri;
  let json = JSON.stringify(doc);
  json += " ".repeat((4 - (json.length % 4)) % 4);
  const out = Buffer.alloc(28 + json.length + data.length);
  const numbers = [0x46546c67, 2, out.length, json.length, 0x4e4f534a];
  numbers.forEach((n, i) => out.writeUInt32LE(n, 4 * i));
  out.write(json, 20);
  out.writeUInt32LE(data.length, 20 + json.length);
  out.writeUInt32LE(0x004e4942, 24 + json.length);
  out.set(data, 28 + json.length);
  return new Uint8Array(out);
}
