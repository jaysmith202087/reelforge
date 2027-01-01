// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** Loads glTF geometry the way the scene format says. Counterpart of `reelforge/gltf_prep.py`. */
import { DoubleSide, type Material, type Mesh, type Object3D } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { linkedUri, type SceneFiles } from "./files";

const LIGHTS = "KHR_lights_punctual";
const GLB_MAGIC = 0x46546c67;
const GLB_JSON = 0x4e4f534a;

type Doc = Record<string, any>;

/** Split a .gltf or .glb into its JSON and, for a .glb, the chunks after it. */
export function readGltf(data: ArrayBuffer): { doc: Doc; rest: Uint8Array | null } {
  const view = new DataView(data);
  const decode = (bytes: Uint8Array) => JSON.parse(new TextDecoder().decode(bytes));
  let doc: Doc;
  let rest: Uint8Array | null = null;
  if (data.byteLength >= 20 && view.getUint32(0, true) === GLB_MAGIC) {
    const end = 20 + view.getUint32(12, true);
    const whole = view.getUint32(8, true) === data.byteLength && end <= data.byteLength;
    if (view.getUint32(4, true) !== 2 || view.getUint32(16, true) !== GLB_JSON || !whole) {
      throw new Error("the .glb is truncated, damaged or not glTF 2.0");
    }
    doc = decode(new Uint8Array(data, 20, end - 20));
    rest = new Uint8Array(data, end);
  } else {
    doc = decode(new Uint8Array(data));
  }
  if (!String(doc?.asset?.version).startsWith("2.")) throw new Error("not a glTF 2.0 file");
  return { doc, rest };
}

/**
 * Remove what the scene file decides (cameras, lights, animations) and keep only the default
 * scene, or every node when the file has no scenes.
 */
export function cleanGltf(doc: Doc): void {
  const nodes: Doc[] = doc.nodes ?? [];
  if (doc.scenes?.length) {
    doc.scenes = [doc.scenes[doc.scene ?? 0]];
  } else {
    const children = new Set(nodes.flatMap((n) => n.children ?? []));
    doc.scenes = [{ nodes: nodes.map((_, i) => i).filter((i) => !children.has(i)) }];
  }
  doc.scene = 0;
  delete doc.cameras;
  delete doc.animations;
  delete doc.extensions?.[LIGHTS];
  for (const node of nodes) {
    delete node.camera;
    delete node.extensions?.[LIGHTS];
  }
}

function writeGlb(doc: Doc, rest: Uint8Array): ArrayBuffer {
  const text = new TextEncoder().encode(JSON.stringify(doc));
  const padded = new Uint8Array(Math.ceil(text.length / 4) * 4).fill(0x20);
  padded.set(text);
  const out = new Uint8Array(20 + padded.length + rest.length);
  const header = [GLB_MAGIC, 2, out.length, padded.length, GLB_JSON];
  const view = new DataView(out.buffer);
  header.forEach((value, i) => view.setUint32(4 * i, value, true));
  out.set(padded, 20);
  out.set(rest, 20 + padded.length);
  return out.buffer;
}

export interface LoadedGltf {
  root: Object3D;
  /** How many nodes in the file have this name. */
  countNamed(name: string): number;
  /** The object made from the node with this name, if it is in the default scene. */
  node(name: string): Object3D | undefined;
  isJoint(name: string): boolean;
}

/** Load the glTF at scene `uri`, whose file is at `url`. */
export async function loadGltf(files: SceneFiles, uri: string, url: string): Promise<LoadedGltf> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`cannot read it: ${response.status}`);
  const { doc, rest } = readGltf(await response.arrayBuffer());
  cleanGltf(doc);
  for (const item of [...(doc.buffers ?? []), ...(doc.images ?? [])]) {
    if (item.uri === undefined || item.uri.startsWith("data:")) continue;
    const found = await files.find(linkedUri(uri, item.uri));
    if (!found) throw new Error(`it needs ${item.uri}, which was not found`);
    // The loader only takes full addresses as they are.
    item.uri = new URL(found, globalThis.location?.href).href;
  }
  const names: (string | undefined)[] = (doc.nodes ?? []).map((n: Doc) => n.name);
  const joints = new Set<number>((doc.skins ?? []).flatMap((s: Doc) => s.joints));
  const gltf = await new GLTFLoader().parseAsync(rest ? writeGlb(doc, rest) : JSON.stringify(doc), "");

  const objects = new Map<number, Object3D>();
  gltf.scene.traverse((object) => {
    const index = gltf.parser.associations.get(object)?.nodes;
    if (index !== undefined) objects.set(index, object);
    const material = (object as Mesh).material as Material | Material[] | undefined;
    // Cycles always renders both sides of a surface.
    for (const m of material ? [material].flat() : []) m.side = DoubleSide;
  });
  return {
    root: gltf.scene,
    countNamed: (name) => names.filter((n) => n === name).length,
    node: (name) => objects.get(names.indexOf(name)),
    isJoint: (name) => joints.has(names.indexOf(name)),
  };
}
