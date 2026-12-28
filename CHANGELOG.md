# Changelog

## Unreleased

- 2026-12-27 (Day 2): Scene file format v0: JSON Schema (`reelforge/schemas/scene-v0.schema.json`) covering clip, glTF reference, assets with licence and fallback, world, camera path, lights, objects, motion and finishing; `reelforge.scene_file` (strict JSON reading, validation with field paths, defaults filled from the schema, glTF/GLB checks, safe file paths); `reelforge validate`; two example scenes; `docs/scene-format.md`. New dependency: `jsonschema` (MIT).

- 2026-12-26 (Day 1): Repo layout (`reelforge/`, `editor/`, `recipes/`, `assets/`, `docs/`, `scripts/`, `tests/`), `pyproject.toml` with `reelforge` console script, CLI `reelforge --version | doctor | paths`, tool discovery for Blender/ffmpeg (`REELFORGE_BLENDER`, `REELFORGE_FFMPEG`), path config (`REELFORGE_CACHE`, `REELFORGE_RENDERS`), MIT header checker, CONTRIBUTING.md, architecture doc, Vite + TypeScript + Three.js editor with placeholder scene and physical-lens FOV conversion, pytest and vitest suites.

- 2026-12-19: Repository created with plan, 120-day roadmap, build rules and MIT licence.
