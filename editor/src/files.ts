// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
/** Where a scene's files come from: the editor's own server, or a folder picked in the browser. */

const CACHE_PREFIX = "cache:";

export interface SceneFiles {
  /** Name to show for the scene file. */
  readonly label: string;
  /** The parsed scene file. */
  readScene(): Promise<unknown>;
  /** URL to load a scene `uri` from, or null when there is no such file. */
  find(uri: string): Promise<string | null>;
  dispose(): void;
}

/**
 * Split a scene `uri` into its root and path. Throws unless it is a plain relative path, by the
 * same rules as `scene_file.resolve_uri`. Scene files get shared, so they may not reach further.
 */
export function splitUri(uri: string): { cache: boolean; path: string } {
  const cache = uri.startsWith(CACHE_PREFIX);
  const path = cache ? uri.slice(CACHE_PREFIX.length) : uri;
  if (!path || /[:\\\0]/.test(path) || path.startsWith("/")) {
    throw new Error(`${uri}: must be a relative path with forward slashes (or cache:<path>)`);
  }
  if (path.split("/").includes("..")) throw new Error(`${uri}: must not contain '..'`);
  return { cache, path };
}

/** The `uri` of a file that a glTF at `gltfUri` links to. */
export function linkedUri(gltfUri: string, link: string): string {
  const path = decodeURIComponent(link);
  if (splitUri(path).cache) throw new Error(`${link}: must be a relative path`);
  return gltfUri.slice(0, Math.max(gltfUri.lastIndexOf("/"), gltfUri.indexOf(":")) + 1) + path;
}

const encodePath = (path: string) => path.split("/").map(encodeURIComponent).join("/");

async function urlIfFound(url: string): Promise<string | null> {
  const response = await fetch(url, { method: "HEAD" });
  // Web servers for single-page apps answer unknown addresses with their HTML page.
  const isPage = response.headers.get("content-type")?.startsWith("text/html");
  if (response.status === 404 || (response.ok && isPage)) return null;
  if (!response.ok) throw new Error(`cannot read ${url}: ${response.status}`);
  return url;
}

/** Scenes served by the editor's server; see `server/scene-files.ts`. */
export class ServedScene implements SceneFiles {
  constructor(readonly label: string) {
    splitUri(label);
  }

  async readScene(): Promise<unknown> {
    const url = await urlIfFound(`/scenes/${encodePath(this.label)}`);
    if (!url) throw new Error(`there is no scene ${this.label}`);
    return (await fetch(url)).json();
  }

  async find(uri: string): Promise<string | null> {
    const { cache, path } = splitUri(uri);
    const folder = this.label.slice(0, this.label.lastIndexOf("/") + 1);
    return urlIfFound(cache ? `/cache/${encodePath(path)}` : `/scenes/${encodePath(folder + path)}`);
  }

  dispose(): void {}
}

/** Names of the scenes the editor's server offers; empty when there is no such server. */
export async function servedScenes(): Promise<string[]> {
  try {
    const response = await fetch("/api/scenes");
    return response.ok ? await response.json() : [];
  } catch {
    return [];
  }
}

/** A scene in a folder the user picked. Nothing is uploaded: files are read in the browser. */
export class PickedScene implements SceneFiles {
  private urls = new Map<string, string>();

  constructor(
    readonly label: string,
    private files: Map<string, File>,
  ) {}

  async readScene(): Promise<unknown> {
    return JSON.parse(await this.files.get(this.label)!.text());
  }

  async find(uri: string): Promise<string | null> {
    const { cache, path } = splitUri(uri);
    if (cache) return urlIfFound(`/cache/${encodePath(path)}`);
    const name = this.label.slice(0, this.label.lastIndexOf("/") + 1) + path;
    const file = this.files.get(name);
    if (!file) return null;
    if (!this.urls.has(name)) this.urls.set(name, URL.createObjectURL(file));
    return this.urls.get(name)!;
  }

  dispose(): void {
    for (const url of this.urls.values()) URL.revokeObjectURL(url);
    this.urls.clear();
  }
}

/** The scene files in a folder from `<input type="file" webkitdirectory>`. */
export function pickedScenes(list: Iterable<File>): PickedScene[] {
  const files = new Map<string, File>();
  for (const file of list) files.set(file.webkitRelativePath || file.name, file);
  return [...files.keys()]
    .filter((name) => name.endsWith(".scene.json"))
    .sort()
    .map((name) => new PickedScene(name, files));
}
