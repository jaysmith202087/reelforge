// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/**
 * Vite plugin that lets the editor read scene files and cached assets from disk, read-only:
 *
 * - `/api/scenes`      names of all `*.scene.json` files, as a JSON list
 * - `/scenes/<path>`   a file in the scene folder (`REELFORGE_SCENES`, else `examples/scenes`)
 * - `/cache/<path>`    a file in the asset cache (`REELFORGE_CACHE`, else `assets/cache`)
 */
import { createReadStream } from "node:fs";
import { readdir, realpath, stat } from "node:fs/promises";
import type { IncomingMessage, ServerResponse } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";

const REPO = fileURLToPath(new URL("../..", import.meta.url));

/** Only kinds of files a scene can use, so that a folder's other contents stay private. */
const TYPES: Record<string, string> = {
  ".json": "application/json",
  ".gltf": "model/gltf+json",
  ".glb": "model/gltf-binary",
  ".bin": "application/octet-stream",
  ".hdr": "application/octet-stream",
  ".exr": "application/octet-stream",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
};

export interface Roots {
  scenes: string;
  cache: string;
}

export function defaultRoots(env: NodeJS.ProcessEnv = process.env): Roots {
  return {
    scenes: path.resolve(env.REELFORGE_SCENES || path.join(REPO, "examples", "scenes")),
    cache: path.resolve(env.REELFORGE_CACHE || path.join(REPO, "assets", "cache")),
  };
}

/** The file at `name` inside `root`, or null. Links that lead out of the root are refused. */
export async function findFile(root: string, name: string): Promise<string | null> {
  const hidden = name.split("/").some((part) => part.startsWith("."));
  if (hidden || /[\\\0:]/.test(name) || !(path.extname(name).toLowerCase() in TYPES)) return null;
  try {
    const base = await realpath(root);
    const file = await realpath(path.join(base, name));
    if (!file.startsWith(base + path.sep) || !(await stat(file)).isFile()) return null;
    return file;
  } catch {
    return null; // does not exist
  }
}

export async function listScenes(root: string): Promise<string[]> {
  const found: string[] = [];
  const walk = async (folder: string, depth: number) => {
    const entries = await readdir(path.join(root, folder), { withFileTypes: true }).catch(() => []);
    for (const entry of entries) {
      const name = folder ? `${folder}/${entry.name}` : entry.name;
      if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
      if (entry.isDirectory() && depth < 4) await walk(name, depth + 1);
      else if (entry.isFile() && entry.name.endsWith(".scene.json")) found.push(name);
    }
  };
  await walk("", 0);
  return found.sort();
}

async function respond(roots: Roots, req: IncomingMessage, res: ServerResponse, next: () => void) {
  const url = (req.url ?? "").split("?")[0];
  const match = /^\/(scenes|cache)\/(.+)$/.exec(url);
  if (url !== "/api/scenes" && !match) return next();
  const fail = (status: number) => {
    res.statusCode = status;
    res.end();
  };
  if (req.method !== "GET" && req.method !== "HEAD") return fail(405);
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("X-Content-Type-Options", "nosniff");
  if (!match) {
    res.setHeader("Content-Type", "application/json");
    return res.end(JSON.stringify(await listScenes(roots.scenes)));
  }
  let name: string;
  try {
    name = decodeURIComponent(match[2]);
  } catch {
    return fail(400);
  }
  const file = await findFile(roots[match[1] as keyof Roots], name);
  if (!file) return fail(404);
  res.setHeader("Content-Type", TYPES[path.extname(name).toLowerCase()]);
  res.setHeader("Content-Length", (await stat(file)).size);
  if (req.method === "HEAD") return res.end();
  createReadStream(file)
    .on("error", () => res.destroy())
    .pipe(res);
}

export function sceneFiles(roots: Roots = defaultRoots()): Plugin {
  const handler = (req: IncomingMessage, res: ServerResponse, next: (error?: unknown) => void) => {
    respond(roots, req, res, next).catch(next);
  };
  return {
    name: "reelforge-scene-files",
    configureServer: (server) => void server.middlewares.use(handler),
    configurePreviewServer: (server) => void server.middlewares.use(handler),
  };
}
