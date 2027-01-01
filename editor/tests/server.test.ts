// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { mkdir, mkdtemp, rm, symlink, writeFile } from "node:fs/promises";
import { createServer, request, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { defaultRoots, sceneFiles } from "../server/scene-files";

let folder: string;
let server: Server;

/** Ask with the exact path; `fetch` would tidy up `..` before sending it. */
function get(target: string, method = "GET"): Promise<{ status: number; type?: string; body: string }> {
  const { port } = server.address() as AddressInfo;
  return new Promise((resolve, reject) => {
    request({ host: "127.0.0.1", port, path: target, method }, (res) => {
      let body = "";
      res.on("data", (chunk) => (body += chunk));
      res.on("end", () =>
        resolve({ status: res.statusCode!, type: res.headers["content-type"], body }),
      );
    })
      .on("error", reject)
      .end();
  });
}

beforeAll(async () => {
  folder = await mkdtemp(path.join(tmpdir(), "reelforge-test-"));
  const scenes = path.join(folder, "scenes");
  await mkdir(path.join(scenes, "sub dir"), { recursive: true });
  await mkdir(path.join(scenes, ".hidden"));
  await mkdir(path.join(folder, "cache"));
  await writeFile(path.join(folder, "secret.json"), "secret");
  await writeFile(path.join(folder, "cache", "sky.hdr"), "hdr");
  await writeFile(path.join(scenes, "one.scene.json"), "{}");
  await writeFile(path.join(scenes, "sub dir", "two.scene.json"), "two");
  await writeFile(path.join(scenes, ".hidden", "x.scene.json"), "hidden");
  await writeFile(path.join(scenes, "notes.txt"), "private");
  await symlink(path.join(folder, "secret.json"), path.join(scenes, "link.json"));

  const plugin = sceneFiles({ scenes, cache: path.join(folder, "cache") }) as any;
  let handler: any;
  plugin.configureServer({ middlewares: { use: (h: unknown) => (handler = h) } });
  server = createServer((req, res) =>
    handler(req, res, () => {
      res.statusCode = 418; // passed on to the rest of Vite
      res.end();
    }),
  );
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
});

afterAll(async () => {
  server.close();
  await rm(folder, { recursive: true });
});

describe("scene file server", () => {
  it("lists scenes", async () => {
    const { body } = await get("/api/scenes");
    expect(JSON.parse(body)).toEqual(["one.scene.json", "sub dir/two.scene.json"]);
  });

  it("serves scenes and cached assets", async () => {
    expect(await get("/scenes/sub%20dir/two.scene.json?t=1")).toEqual({
      status: 200,
      type: "application/json",
      body: "two",
    });
    expect((await get("/cache/sky.hdr")).body).toBe("hdr");
    expect(await get("/cache/sky.hdr", "HEAD")).toMatchObject({ status: 200, body: "" });
  });

  it.each([
    "/scenes/none.json",
    "/scenes/../secret.json",
    "/scenes/%2e%2e/secret.json",
    "/scenes/%2e%2e%2fsecret.json",
    "/scenes/sub%20dir/..%2f..%2fsecret.json",
    "/scenes/..%5csecret.json",
    "/scenes//etc/passwd",
    "/scenes/link.json",
    "/scenes/notes.txt",
    "/scenes/.hidden/x.scene.json",
    "/scenes/one.scene.json%00.json",
    "/cache/none.hdr",
  ])("does not serve %s", async (target) => {
    expect(await get(target)).toMatchObject({ status: 404, body: "" });
  });

  it("is read-only and leaves other addresses alone", async () => {
    expect((await get("/scenes/one.scene.json", "POST")).status).toBe(405);
    expect((await get("/scenes/%ff.json")).status).toBe(400);
    expect((await get("/src/main.ts")).status).toBe(418);
  });

  it("folders can be set with environment variables", () => {
    expect(defaultRoots({}).scenes).toMatch(/examples.scenes$/);
    const env = { REELFORGE_SCENES: folder, REELFORGE_CACHE: path.join(folder, "c") };
    expect(defaultRoots(env)).toEqual({ scenes: folder, cache: path.join(folder, "c") });
  });
});
