# Architecture (v0 layout)

```
text request
   │  scene planner            (reelforge/, Phase 5)
   ▼
recipe library                 (recipes/*.json + CC0 assets in assets/cache/)
   │  compile
   ▼
scene file = glTF + JSON sidecar  (docs/scene-format.md)
   ├──► Three.js editor preview   (editor/, docs/editor.md)
   └──► Blender Cycles render     (blender -b subprocess, Days 3–5)
            │
            ▼
       ffmpeg finishing (subprocess) ──► realism checker (OpenCV) ──► clip.mp4
```

Scene files are read through `reelforge.scene_file.load_scene`, which validates them and fills in
every default, so renderers never need their own default values.

External programs are discovered by `reelforge.tools` (`reelforge doctor`), with
`REELFORGE_BLENDER` / `REELFORGE_FFMPEG` overrides. Project locations come from
`reelforge.paths` (`reelforge paths`), with `REELFORGE_CACHE` / `REELFORGE_RENDERS` overrides.
`reelforge.blender` starts Blender with a job file, runs a build script inside it and reads back the
frame ([blender-runner.md](blender-runner.md)). `reelforge.scene_render` uses it to turn a scene file
into a picture (`reelforge still`) or, with `reelforge.video` running ffmpeg, a clip
(`reelforge render`). `reelforge.camera_moves` writes camera paths for a dolly, pan or orbit.
The editor has its own TypeScript scene reader, which uses the same JSON Schema, and its own builder
([editor.md](editor.md)). `tests/fixtures/viewer-parity.json` ties the two readers together: Python
writes it and the editor's tests must get the same results.
It converts physical lens settings (focal length, sensor width, sensor fit) to a
Three.js vertical FOV in `editor/src/camera.ts`, mirroring Blender's sensor-fit rules so
both renderers frame the same shot.
