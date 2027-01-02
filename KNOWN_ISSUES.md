# Known issues

- Asset hosts api.polyhaven.com, dl.polyhaven.org and ambientcg.com are blocked from the cloud workspace until allowed in claude.ai Settings > Capabilities. Use procedural fallbacks meanwhile. Still blocked on 2027-01-01. Jared last reminded: 2026-12-27 (remind at most once a week).
- The `blender -b` path is tested with Ubuntu's Blender 4.0.2 only: download.blender.org is blocked from the cloud workspace. Blender 4.2–5.x as an installed program is untested (5.3.1 is covered through pip bpy), and so are macOS and Windows.
- glTF nodes that are joints of a skeleton cannot be moved by a motion track yet; the render stops with a clear message.
- The physical sky differs between Blender versions: 5.x uses the newer multiple-scattering sky, 4.x the older one, which is less blue. Brightness is matched, colour is not.
- A `hold` jump becomes a one-frame straight move between two Blender keyframes. That is invisible now, but would smear once motion blur is on (Day 12): make those keyframes constant then.
- The viewer's AgX colours are Three.js's approximation. Flat colours came out up to 9 levels (of 255) off in greys and up to 46 in one channel for dark, saturated colours. `scripts/check_parity.py` writes flat colours side by side, which shows this well. Day 11 (colour pipeline) should decide whether the viewer needs Blender's exact curve.
- The parity check (`scripts/check_parity.py`) looks at outlines only, so wrong UVs, textures or light directions are not caught by it. It draws every surface flat by changing Three.js's shader text; if a Three.js update renames that line, the check stops with a message.
- The viewer has no bounced light, so shiny objects reflect black where the render shows the ground (see docs/editor.md).
- The viewer cannot read glTF files with Draco, Meshopt or KTX2 compression. Check this when Day 28 picks Poly Haven model formats.
- The viewer's sky is measured in Blender 5; with Blender 4.x the render's sky is less blue. Near sunset (sun below about 3 degrees) the viewer's sky can be 25% or more too dark near the horizon.
- YouTube is blocked from the cloud workspace (bot check). Realism study items go to STUDY_QUEUE.md.
