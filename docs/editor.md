# Editor: the Three.js viewer

The viewer plays a [scene file](scene-format.md) in the browser, in real time, with the framing of
the Blender render. Use it to check a camera move before spending minutes on a render.

```bash
cd editor
npm install
npm run dev          # http://127.0.0.1:5173
```

- **Scene list**: every `*.scene.json` in `examples/scenes/`. Use another folder with
  `REELFORGE_SCENES=/path/to/scenes npm run dev`.
- **Open folder…**: show scenes from any folder on your computer. The files are read in the browser
  and are not uploaded. Pick the folder that holds the scene file and everything it uses.
- **Address**: `?scene=courtyard.scene.json&frame=24` opens one scene at one frame.
- **Keys**: space plays and pauses, arrow keys step one frame (ten with shift), Home and End jump.
  Playback loops, and skips frames when the computer cannot keep up.

`npm run build` followed by `npm run preview` serves the finished build in the same way.

## What matches the render

Camera position, aim, roll, lens, sensor fit and clip shape; all motion and interpolation; shapes,
UVs, textures, glTF geometry and models; HDRI orientation; direction, strength and colour of the
sun, lights and sky. The default sky is drawn from colours measured in Blender 5, usually within
about 10% (less exact while the sun is near or below the horizon).

Invalid scenes are refused with the same rules as `reelforge validate`. Missing assets show their
fallback, as in the render.

## Checking the framing

```bash
python scripts/check_parity.py examples/scenes/courtyard.scene.json --frames 0,24
```

draws the same frames with Blender and with the viewer in a headless Chromium, measures how far the
outlines are apart, and fails if they differ by more than 0.05% of the picture's longer side
(a quarter of a pixel at 480 pixels; twice that for a single part of the picture). It writes render,
viewer and their difference side by side to `renders/parity/`. In the tests, the two agree within
about 0.1 pixels.

It needs Blender, `npm install` in `editor/`, and `playwright install chromium`. Both sides draw the
scene without its lights, sky and textures, every surface in one flat colour, because shading differs
for the reasons below. So it checks the camera, geometry and motion, not the look. Scenes with hardly
any outlines, such as an empty sky, cannot be measured and are reported as different.

`tests/test_parity.py` does the same for sensor fits, portrait clips, roll, zoom, and moving objects
and glTF nodes, and checks that small mistakes are noticed.

## What does not

- No depth of field (Day 13), motion blur, noise or finishing (`post`).
- No bounced light: shaded sides are darker, and shiny things reflect the sky and lights but not the
  ground or other objects.
- Shadows have hard edges. Only the four strongest lights cast them, suns first, and `area` lights
  cast none. Sun shadows reach about 2.5 times the distance to the camera's subject.
- AgX colours come from Three.js's approximation: greys differ by up to about 10 of 255 levels, and
  dark, saturated colours by more.
- `sha256` values are not checked; `reelforge validate` does that.
- glTF files with Draco, Meshopt or KTX2 compression cannot be read.

## How it works

| File in `editor/` | Job |
|------|-----|
| `src/schema.ts` | Checks a scene against the Python package's JSON Schema and fills in defaults |
| `src/scene.ts` | Types and the rules across fields |
| `src/motion.ts` | Keyframes, camera state, light colours (port of `rf_math.py`) |
| `src/gltf.ts`, `src/files.ts` | glTF clean-up; finding files on the server or in a picked folder |
| `src/build.ts`, `src/sky.ts` | Scene to Three.js objects (counterpart of `build_scene.py`) |
| `src/viewer.ts`, `src/playback.ts`, `src/main.ts` | Drawing, the clock and the page |
| `server/scene-files.ts` | Read-only access to scene and cache files, on 127.0.0.1 only |

Two files come from the Python side and have to be made again when it changes. Tests fail as a
reminder:

- `python scripts/make_parity_fixture.py` after changing the schema, `scene_file.py` or `rf_math.py`.
  The editor's tests compare their results with it.
- `python scripts/make_sky_table.py` after changing the sky in `build_scene.py` (needs Blender 5).

The `#viewport` element has `data-state`: `loading`, `ready` once the asked frame is on screen, or
`error`. Scripts that drive the page can wait for it.
