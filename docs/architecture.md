# Architecture (v0 layout)

```
text request
   │  scene planner            (reelforge/, Phase 5)
   ▼
recipe library                 (recipes/*.json + CC0 assets in assets/cache/)
   │  compile
   ▼
scene file = glTF + JSON sidecar  (Day 2)
   ├──► Three.js editor preview   (editor/, Day 6)
   └──► Blender Cycles render     (blender -b subprocess, Days 3–5)
            │
            ▼
       ffmpeg finishing (subprocess) ──► realism checker (OpenCV) ──► clip.mp4
```

External programs are discovered by `reelforge.tools` (`reelforge doctor`), with
`REELFORGE_BLENDER` / `REELFORGE_FFMPEG` overrides. Project locations come from
`reelforge.paths` (`reelforge paths`), with `REELFORGE_CACHE` / `REELFORGE_RENDERS` overrides.
The editor converts physical lens settings (focal length, sensor width, sensor fit) to a
Three.js vertical FOV in `editor/src/camera.ts`, mirroring Blender's sensor-fit rules so
both renderers frame the same shot.
