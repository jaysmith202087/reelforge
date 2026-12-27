// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Jared Smith and ReelForge contributors
import { defineConfig } from "vitest/config";

export default defineConfig({
  server: { host: "127.0.0.1" },
  build: { outDir: "dist", chunkSizeWarningLimit: 1000 },
  test: { environment: "node", include: ["tests/**/*.test.ts"] },
});
