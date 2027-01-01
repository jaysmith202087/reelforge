// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import { sceneFiles } from "./server/scene-files.ts";

const here = (name: string) => fileURLToPath(new URL(name, import.meta.url));

export default defineConfig({
  plugins: [sceneFiles()],
  // The scene schema is shared with the Python package, outside the editor folder.
  server: { host: "127.0.0.1", fs: { allow: [here("."), here("../reelforge/schemas")] } },
  preview: { host: "127.0.0.1" },
  build: { outDir: "dist", chunkSizeWarningLimit: 1200 },
  test: { environment: "node", include: ["tests/**/*.test.ts"] },
});
