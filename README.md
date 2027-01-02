# ReelForge

Open-source realistic video generation built on **Blender** and **Three.js**.

Type a request like *"rainy city street at night, slow dolly forward, 8 seconds"* and ReelForge
picks a scene recipe from its library, builds the scene, lets you preview and adjust it in a
Three.js editor, and renders the final clip in Blender Cycles with a camera-like finish (motion
blur, grain, lens effects, grade).

> Status: in development (120-day build, Dec 20, 2026 – Apr 18, 2027). See [ROADMAP.md](ROADMAP.md).

## How it works

1. **Scene planner** matches your request to a recipe and fills its settings.
2. **Recipe library**: written scene recipes plus free CC0 assets (Poly Haven, ambientCG), fetched on demand.
3. **Scene file**: glTF + a JSON sidecar shared by both renderers.
4. **Three.js editor**: real-time preview; adjust camera, time of day, framing.
5. **Blender renderer**: headless Cycles render of the final frames.
6. **Finishing** with ffmpeg, then a **realism checker** that flags what looks fake.

Recipes are informed by studying real footage (camera height, lens, motion blur, shake, light).
No footage is downloaded, stored or shipped: recipes keep only notes and a reference link.

## Developer quick start

```bash
python -m pip install -e ".[dev]"
reelforge doctor      # finds Blender and ffmpeg (run as separate programs)
reelforge paths       # shows recipe, asset cache and render folders
reelforge validate examples/scenes/*.scene.json   # checks scene files
reelforge still examples/scenes/courtyard.scene.json   # renders one frame of a scene
reelforge render examples/scenes/courtyard.scene.json --scale 0.5   # renders the clip to MP4
reelforge smoke       # renders one small test frame with Blender (4.2 or newer)
python scripts/check_parity.py examples/scenes/courtyard.scene.json   # viewer and render frame alike?
pytest
cd editor && npm install && npm run dev   # plays scene files at http://127.0.0.1:5173
```

Scene files are described in [docs/scene-format.md](docs/scene-format.md).
Running Blender is described in [docs/blender-runner.md](docs/blender-runner.md), the viewer in
[docs/editor.md](docs/editor.md).
See [CONTRIBUTING.md](CONTRIBUTING.md) for the layout and the quality gate.

## Quality goal

For scene types in the library, clips that look as real as output from open video models
such as Wan 2.2, measured with a blind side-by-side test. Realistic close-up people and
open-ended prompts are out of scope for the core; an optional "AI finish" plugin can pass a
render through an open video model on a GPU machine.

## Licence

ReelForge's code is MIT. Blender (GPL) and ffmpeg (LGPL/GPL) are run as separate programs.
Assets are CC0; each cached asset keeps a licence record.
