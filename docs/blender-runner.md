# Blender runner

`reelforge.blender` runs Blender as a separate program and returns one rendered frame.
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

This writes the first frame to the renders folder (`--out` picks another file). `--scale` changes
the size and keeps the framing. Missing assets are listed and replaced by their fallbacks. In
Python: `reelforge.scene_render.render_still(scene, out)`.

How it works: `reelforge.scene_render` loads the scene with every default filled in, and
`reelforge.gltf_prep` writes a cleaned temporary copy of each glTF (no cameras, lights or
animations; unique node names, so motion tracks find their object). `build_scene.py` then builds it
inside Blender, with `rf_math.py` and `rf_shapes.py` holding the parts that do not need Blender.

Not used yet: motion after the start of the clip, `shutter_angle_deg` and `post`.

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
Ubuntu's `blender` package also needs `python3-numpy`, or glTF import fails.
To use `bpy` for `reelforge smoke`, set `REELFORGE_BPY_PYTHON` to that Python.
