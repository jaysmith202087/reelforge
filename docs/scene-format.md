# Scene file format v0

A scene file describes one shot. It is a JSON sidecar, usually named `something.scene.json`,
that can point to a glTF file for geometry. The Three.js preview and the Blender render both
read it, so what you frame in one should match the other.

- Schema: [`reelforge/schemas/scene-v0.schema.json`](../reelforge/schemas/scene-v0.schema.json).
  Every field, range and default is defined there.
- Examples: [`examples/scenes/`](../examples/scenes)
- Check a file: `reelforge validate my.scene.json`

The smallest valid file:

```json
{
  "format": "reelforge-scene",
  "version": 0,
  "clip": { "duration_s": 2 },
  "camera": { "path": [{ "t": 0, "position": [4, 1.6, 5], "look_at": [0, 0.5, 0] }] }
}
```

## Conventions

| Topic | Rule |
|-------|------|
| Units | Metres, seconds, degrees. Lens and sensor in millimetres. |
| Axes | Right-handed, Y up, the same as glTF and Three.js. The Blender builder converts to Z up. |
| `rotation_deg` | `[x, y, z]`, combined as the matrix `Rx * Ry * Rz` (Three.js order `XYZ`). |
| Unrotated camera | Looks along -Z with +Y up. |
| Sun direction | `azimuth_deg` is clockwise seen from above: 0 is -Z, 90 is +X. `elevation_deg` is the height above the horizon. The direction towards the sun is `(sin az * cos el, sin el, -cos az * cos el)`. |
| Colours | sRGB hex such as `#8a6a45`. Renderers convert to linear. |
| Frames | `floor(duration_s * fps + 0.5)`, at least 1. Frame `n` shows time `n / fps`, starting at 0. |

## Sections

| Key | What it holds |
|-----|---------------|
| `clip` | Size in pixels (even numbers, because H.264 needs them), `fps`, `duration_s` |
| `gltf` | Optional `.gltf` or `.glb` geometry. Cameras, lights and animations inside it are ignored: the sidecar decides |
| `assets` | Downloaded HDRIs, textures and models, each with a licence record and a fallback |
| `world` | Background and ambient light: `sky`, `hdri` or `color` |
| `camera` | Lens, sensor, f-stop, shutter angle and the camera path |
| `lights` | `sun`, `point`, `spot` or `area` |
| `objects` | Simple shapes (`primitive`) and placed assets (`model`) |
| `motion` | Keyframes for objects or for named nodes in the glTF |
| `post` | Finishing amounts such as `grain` and `vignette`; 0 is off |
| `seed` | Seed for anything random |
| `extras` | Free-form data that renderers ignore. Unknown keys anywhere else are errors, which catches typos |

### Camera

- Each keyframe needs either `look_at` (with optional `roll_deg`) or `rotation_deg`. One path
  uses one style throughout.
- When `look_at` is directly above or below the camera, -Z is used as the up direction.
- A keyframe can override `lens_mm` and `focus_distance_m`, for zooms and focus pulls. A
  keyframe without them uses the camera's own value.
- `f_stop: null` (the default) keeps everything sharp. With an f-stop, focus is
  `focus_distance_m`, or the `look_at` point if that is absent. Between a keyframe that follows the
  point and one with its own distance, focus moves from one to the other.
- The camera must not pass through its `look_at` point: there is no direction to look in, and the
  render stops with a message.
- `roll_deg` turns the camera anticlockwise as seen from behind it, like `rotation_deg` Z.
- `sensor_fit: "auto"` applies `sensor_mm` to the longer image side, as Blender does.
- `shutter_angle_deg: 180` exposes for half of each frame. 0 turns motion blur off.

### Keyframes

- Times must increase. Before the first keyframe and after the last, the value holds.
- `interpolation` describes the way to the *next* keyframe: `linear`, `ease` (slow start and
  stop, `3u² - 2u³`) or `hold` (jump at the next keyframe). Cameras default to `ease`, objects to
  `linear`.
- Rotations interpolate per axis, so 0 to 720 on Y is two full turns.
- In `motion`, each of `position`, `rotation_deg` and `scale` is optional. A channel
  interpolates between the keyframes that set it, and replaces the object's or node's own value.
  A channel that is never set keeps that value.
- A frame within a microsecond of a keyframe counts as being on it.
- Positions travel in straight lines. For arcs, use many short steps: `reelforge.camera_moves` writes
  the keyframes for a `dolly`, `pan` or `orbit`, for example
  `"path": orbit([0, 1.6, 5], [0, 1, 0], degrees=60, duration_s=4)`.

### Lights

- `power_w` is radiant watts as in Blender, and `irradiance_w_m2` is the sun's strength.
- Give `color` or `temperature_k`, not both. White is used if neither is set.
- `world` of type `sky` draws the sky without direct sunlight. Add a `sun` light for shadows,
  normally with the same elevation and azimuth. At `strength` 1 the sky matches a sun of 3 W/m²,
  the default `irradiance_w_m2`.
- `temperature_k` changes the tint, not the amount of light. A `color` darker than white also
  dims the light.
- `point`, `spot` and `area` lights show up in reflections but not as shapes in the shot.

### HDRI worlds

At `rotation_deg` 0 the middle of the image faces +X (azimuth 90), as in Three.js. Positive values
turn it clockwise seen from above, like an azimuth. A `sky` fallback uses its own sun azimuth and
ignores `rotation_deg`; the world's `strength` applies to both.

### Objects

`size` is the full width, height and depth in metres, before `scale`. Shapes are centred on
`position`. A `plane` lies flat facing up and ignores the height. Cylinders and cones stand
along Y.

A primitive's textures use the same UVs as the matching Three.js geometry, covering each shape once.

- `color_texture` replaces `color`, and `roughness_texture` replaces `roughness` (green channel,
  read as plain numbers). `normal_texture` is an OpenGL normal map (green is up).
- When a texture file is missing, its fallback colour is used instead. For roughness that is the
  green value (`#808080` is about 0.5); a missing normal map leaves the surface flat.

When a model file is missing, its fallback shape stands on the object's `position`, because models
normally have their origin at the base.

### Files

- `uri` is relative to the scene file's folder. `cache:polyhaven/x.hdr` looks in the asset cache.
- Absolute paths, `..`, web addresses and links that leave the folder are rejected, so a scene
  someone sends you cannot read other files on your computer.
- A missing glTF is an error. A missing asset is a warning, because its `fallback` is used.
- Cameras, lights and animations inside a glTF are ignored, and only its default scene is used.
- `sha256` is optional and is checked when present.

## Validation

```bash
reelforge validate examples/scenes/*.scene.json
reelforge validate --strict my.scene.json     # warnings also fail
reelforge validate --no-files my.scene.json   # skip checks on the glTF and assets
reelforge validate --json my.scene.json       # for other tools
```

The exit code is 0 when every file is valid and 1 otherwise. From Python:

```python
from reelforge.scene_file import load_scene

scene = load_scene("my.scene.json")  # raises SceneFileError, or returns all defaults filled in
```

Renderers should use this filled-in form instead of repeating defaults.

## Versions

`version` is a whole number. While it is 0 the format can still change between releases.
