# Known issues

- Asset hosts api.polyhaven.com, dl.polyhaven.org and ambientcg.com are blocked from the cloud workspace until allowed in claude.ai Settings > Capabilities. Use procedural fallbacks meanwhile. Still blocked on 2026-12-30. Jared last reminded: 2026-12-27 (remind at most once a week).
- The `blender -b` path is tested with Ubuntu's Blender 4.0.2 only: download.blender.org is blocked from the cloud workspace. Blender 4.2–5.x as an installed program is untested (5.3.1 is covered through pip bpy), and so are macOS and Windows.
- glTF nodes that are joints of a skeleton cannot be moved by a motion track yet; the render stops with a clear message.
- The physical sky differs between Blender versions: 5.x uses the newer multiple-scattering sky, 4.x the older one, which is less blue. Brightness is matched, colour is not.
- A `hold` jump becomes a one-frame straight move between two Blender keyframes. That is invisible now, but would smear once motion blur is on (Day 12): make those keyframes constant then.
- YouTube is blocked from the cloud workspace (bot check). Realism study items go to STUDY_QUEUE.md.
