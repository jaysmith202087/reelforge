# Changelog

## Unreleased

- 2026-12-30 (Day 5): Animation and video: `reelforge render scene.json` renders a clip to MP4 (`--frames`, `--scale`, `--samples`, `--keep-frames`). Camera path, zoom, focus pull, object and glTF node motion now play, with linear, ease and hold interpolation. New `reelforge.blender.render_frames` (many frames in one Blender run, with a callback per frame), `reelforge.video.encode_frames` (ffmpeg, H.264, BT.709, exact NTSC rates), `reelforge.scene_render.render_clip` and `reelforge.camera_moves` (dolly, pan, orbit). `reelforge still --frame N` renders any frame. Render noise now differs from frame to frame.

- 2026-12-29 (Day 4): Scene file to Blender: `reelforge still scene.json` renders the first frame. `blender_scripts/build_scene.py` builds primitives with Three.js-compatible UVs, materials and textures, glTF geometry, instanced models, sky / HDRI / colour worlds, sun, point, spot and area lights (kelvin or colour), and the camera (lens, sensor fit, clipping, depth of field). `reelforge.gltf_prep` cleans glTF files before import; `reelforge.scene_render.render_still`; validation now also checks the files a model asset points to. Scene format docs now define roll direction, HDRI orientation, texture and fallback rules. The courtyard example has a larger ground plane.

- 2026-12-28 (Day 3): Blender runner: `reelforge.blender.render_frame` runs a build script in a separate Blender process and renders one Cycles CPU frame to PNG, with timeout, log capture, error reports and safe output replacement; `reelforge smoke` test render; `docs/blender-runner.md`. Blender is now required in `reelforge doctor` (4.2+), is also found in the usual install folders, and `REELFORGE_BPY_PYTHON` selects pip `bpy` for tests. New optional extra `bpy`; `opencv-python-headless` (Apache-2.0) added to `dev`.

- 2026-12-27 (Day 2): Scene file format v0: JSON Schema (`reelforge/schemas/scene-v0.schema.json`) covering clip, glTF reference, assets with licence and fallback, world, camera path, lights, objects, motion and finishing; `reelforge.scene_file` (strict JSON reading, validation with field paths, defaults filled from the schema, glTF/GLB checks, safe file paths); `reelforge validate`; two example scenes; `docs/scene-format.md`. New dependency: `jsonschema` (MIT).

- 2026-12-26 (Day 1): Repo layout (`reelforge/`, `editor/`, `recipes/`, `assets/`, `docs/`, `scripts/`, `tests/`), `pyproject.toml` with `reelforge` console script, CLI `reelforge --version | doctor | paths`, tool discovery for Blender/ffmpeg (`REELFORGE_BLENDER`, `REELFORGE_FFMPEG`), path config (`REELFORGE_CACHE`, `REELFORGE_RENDERS`), MIT header checker, CONTRIBUTING.md, architecture doc, Vite + TypeScript + Three.js editor with placeholder scene and physical-lens FOV conversion, pytest and vitest suites.

- 2026-12-19: Repository created with plan, 120-day roadmap, build rules and MIT licence.
