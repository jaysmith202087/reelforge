# Blender runner

`reelforge.blender` runs Blender as a separate program and returns rendered frames.
ReelForge itself never imports `bpy`; only the files in `reelforge/blender_scripts/` do, and
they run inside Blender.

## Getting Blender

Install Blender 4.2 or newer from <https://www.blender.org/download/>. `reelforge doctor` shows
which copy is used. Search order:

1. `REELFORGE_BLENDER`: path to the program (on macOS the `Blender.app` folder works too)
2. `REELFORGE_BPY_PYTHON`: tests and CI only, see below
3. `blender` on PATH
4. usual install folders: `/Applications`, `Program Files\Blender Foundation`, `/opt`, home, snap

If one of the variables is set but wrong, ReelForge says so and does not try another copy.

Check that rendering works:

```bash
reelforge smoke                 # writes renders/smoke.png (480x270, 16 samples)
reelforge smoke --verbose       # with Blender's own output
```

## Rendering a scene file

```bash
reelforge still examples/scenes/courtyard.scene.json --scale 0.5 --samples 32
```

This writes one frame to the renders folder: the first, or `--frame N` counted from 0 (`--out` picks
another file). `--scale` changes
the size and keeps the framing. Missing assets are listed and replaced by their fallbacks. In
Python: `reelforge.scene_render.render_still(scene, out)`.

How it works: `reelforge.scene_render` loads the scene with every default filled in, and
`reelforge.gltf_prep` writes a cleaned temporary copy of each glTF (no cameras, lights or
animations; unique node names, so motion tracks find their object). `build_scene.py` then builds it
inside Blender, with `rf_math.py` and `rf_shapes.py` holding the parts that do not need Blender.

### The whole clip

```bash
reelforge render examples/scenes/courtyard.scene.json --scale 0.5 --samples 16
reelforge render my.scene.json --frames 24-47 --keep-frames renders/my-frames
```

All frames are rendered in one Blender run, then ffmpeg (also a separate program) joins them into an
H.264 MP4 with BT.709 colour. `--scale` is rounded to an even size, which H.264 needs. Frames are
temporary unless `--keep-frames` names a folder. In Python: `reelforge.scene_render.render_clip`, or
`reelforge.blender.render_frames` and `reelforge.video.encode_frames` for the two halves.

- `build_scene.py` works out every pose with `rf_math.py` and gives Blender one keyframe per frame, so
  Blender's own easing is never involved. Blender's frame numbers equal the scene format's.
- Noise differs between frames but depends only on the seed and frame number: `still --frame 30` is the
  same picture as frame 30 of the clip.
- Rough speed: the courtyard example (48 frames, 960x540, 16 samples) takes 9 minutes on 2 CPU cores.

Not used yet: `shutter_angle_deg` (motion is sharp until motion blur arrives) and `post`.

## Rendering a frame from Python

```python
from reelforge.blender import FrameSettings, render_frame

result = render_frame(
    "my_scene.py", "out/frame.png",
    FrameSettings(width=960, height=540, samples=32),
    params={"sun_strength": 2.0},
    timeout=300,
)
```

`my_scene.py` is a build script: a Python file with `build(params)` that fills the empty scene and
sets `bpy.context.scene.camera`. It may import files next to it. See
`reelforge/blender_scripts/smoke_scene.py`.

- Rendering is Cycles on the CPU. The same seed on the same Blender gives the same frame.
- Blender runs with `--factory-startup`, so your add-ons and preferences do not change renders.
- The output file is replaced only when a complete frame of the right size exists.
- Failures raise `BlenderError` with the script's traceback or Blender's last output (`.log`);
  going over `timeout` stops Blender and raises `BlenderTimeout`.

## Tests and CI

`pip install -e ".[dev,bpy]"` adds the pip `bpy` module (GPL, about 1 GB, Python 3.13 only).
Render tests run with `bpy` and with an installed `blender`, and skip whichever is missing.
`REELFORGE_REQUIRE_RENDER=bpy` (or `cli`, or `bpy,cli`) makes a missing one fail instead.
Add `viewer` to also require the Chromium that `tests/test_parity.py` compares with.
Ubuntu's `blender` package also needs `python3-numpy`, or glTF import fails.
To use `bpy` for `reelforge smoke`, set `REELFORGE_BPY_PYTHON` to that Python.
