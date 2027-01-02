# ReelForge 120-Day Roadmap

Day 1 = Dec 20, 2026. Day 120 = Apr 18, 2027. One day per daily build run, counted by day
number (a missed run delays work, it never skips it). Tick a day with the date and a 1–2 line note.

Plan doc: https://claude.ai/artifact/M5iSqA67fdNMxAAuxNopZj

Items marked **(study)** need YouTube, which the cloud workspace cannot reach. Do the build part,
then add the study part to STUDY_QUEUE.md for the Claude in Chrome realism study run.
Items marked **(Jared)** need Jared: prepare everything in docs/ and say so in the notification.

## Phase 1 — Foundation (Days 1–10, Dec 20–29) — gate: v0.1 tag

- [x] Day 1: Repo layout (`reelforge/` Python package, `editor/` Vite + TypeScript + Three.js app, `recipes/`, `assets/` cache dir in .gitignore, `docs/`), pyproject, package.json, MIT headers, CONTRIBUTING.md, CLAUDE.md with the build rules.
  - 2026-12-26: Built the layout, `reelforge` CLI (`--version`, `doctor` finds Blender/ffmpeg as subprocesses with env overrides, `paths`), MIT SPDX header checker (`scripts/check_headers.py`, enforced by pytest), editor (Vite 8 + TS + Three.js 0.188) with lens→FOV helpers matching Blender sensor fit; 18 pytest + 7 vitest. Decision: Blender is optional in `doctor` until the Day 3 runner; render smoke test joins the gate on Day 3. CLAUDE.md already existed from the plan commit.
- [x] Day 2: Scene file format v0: JSON Schema for the sidecar (camera: lens mm, sensor, f-stop, shutter angle, path keyframes; lights; assets; motion; post) + glTF reference; validator + tests.
  - 2026-12-27: Built the schema, `reelforge.scene_file` (validate / load with defaults filled) and `reelforge validate`; docs/scene-format.md; 2 examples. Decisions: Y-up metres like glTF, times in seconds, Euler `Rx*Ry*Rz`, sidecar overrides glTF cameras/lights, added `objects` and `world` because Day 4 needs them, every asset must have a licence and fallback. Renderers should read `load_scene()` output, not repeat defaults. Follow-up: Day 6 viewer needs the same filled-in form.
- [x] Day 3: Blender runner: find/install Blender (pip `bpy` 5.x for tests, `blender -b` CLI for users), run a Python build script in a subprocess, render one frame in Cycles CPU; tests with a tiny scene.
  - 2026-12-28: Built `reelforge.blender` (job file in, PNG + result file out), `blender_scripts/driver.py` + `smoke_scene.py`, `reelforge smoke` (now the gate's render smoke test). Tested with pip bpy 5.3.1 and a real `blender -b` (Ubuntu's 4.0.2). Decisions: minimum Blender 4.2, no automatic download (doctor says where to get it), bpy only when `REELFORGE_BPY_PYTHON` is set, denoising off until Day 16. Day 4: add a build script next to `smoke_scene.py` that takes `load_scene()` output through `params`. Follow-up: Day 9 CI should set `REELFORGE_REQUIRE_RENDER=bpy`.
- [x] Day 4: Scene file → Blender builder: ground plane, primitives, glTF import, world HDRI or sky, sun; camera from sidecar (focal length, sensor, DOF).
  - 2026-12-29: Built `blender_scripts/build_scene.py` (+ `rf_math.py`, `rf_shapes.py`), `reelforge.gltf_prep`, `reelforge.scene_render.render_still` and `reelforge still`. All scene parts are built, posed at t = 0. Decisions: sky scaled so strength 1 matches a 3 W/m² sun; glTF animations ignored (sidecar motion decides); models are collection instances; lights hidden from the camera; UVs equal to Three.js. Tested on bpy 5.3.1 and `blender -b` 4.0.2. Day 5: `build()` already maps object ids and glTF nodes to Blender objects; sample rotations per frame, because the format interpolates scene-axis Euler angles.
- [x] Day 5: Animation: camera path keyframes (dolly, pan, orbit), frame range, fps; render a 2-second 540p test sequence; frames → MP4 with ffmpeg.
  - 2026-12-30: Built keyframe sampling in `rf_math.py`, animated camera/objects/glTF nodes in `build_scene.py`, `render_frames`, `reelforge.video` (ffmpeg), `render_clip`, `reelforge.camera_moves` and a basic `reelforge render` (`still` gained `--frame`). Rendered the courtyard: 48 frames, 960x540, 16 samples, 9 min on 2 cores. Decisions: one Blender keyframe per frame, so easing is ours; arcs are written as short straight steps, no format change; noise changes per frame but repeats per seed. Day 6: port `segment`/`camera_state` to TypeScript. Day 8: add `--quality` and progress to the existing `render`. Day 12: see KNOWN_ISSUES on `hold` jumps.
- [x] Day 6: Three.js viewer: load the same scene file (glTF + sidecar), matching camera lens/FOV and path, play/scrub timeline.
  - 2026-12-31: Built the viewer (docs/editor.md): scene reader on the shared JSON Schema, `motion.ts` port of `rf_math`, builder with lights, sky, HDRI, textures, glTF and models, timeline, scene list and folder picker. Compared 5 frames with Blender by eye: framing, lens, roll, UVs and light agree. Decisions: a Python-made fixture keeps both readers equal; the sky is a table measured in Blender; files are served read-only on 127.0.0.1. Day 7: open `?scene=…&frame=N`, wait for `#viewport[data-state=ready]`, screenshot the canvas. Day 11: viewer AgX differs slightly, see KNOWN_ISSUES. Day 13: `setTime` already returns the focus distance.
- [x] Day 7: Parity test: render the same frame in Three.js (headless via Playwright Chromium) and Blender; compare framing (camera matches within tolerance).
  - 2027-01-01: Built `scripts/check_parity.py` (measures shift, zoom, turn and the worst part of the picture) and `tests/test_parity.py`. Viewer and render agree within about 0.1 px at 480 px with bpy 5.3.1 and `blender -b` 4.0.2; a 0.6% lens error, one late frame or a stuck object is caught. Decisions: compare outlines of flat-coloured scenes, since shading differs on purpose; tolerance 0.05% of the longer side; Python Playwright, dev only. Day 9: CI needs `npm ci`, `playwright install chromium` and `REELFORGE_REQUIRE_RENDER=bpy,viewer`. Day 12: motion blur must stay off in `outline_scene.py`.
- [ ] Day 8: CLI `reelforge render scene.json --out clip.mp4 --quality draft|final`; progress output; render settings presets.
- [ ] Day 9: GitHub Actions CI: lint (ruff, eslint), tests, a 4-frame draft render with bpy, editor build.
- [ ] Day 10: Review day: README quick start, CHANGELOG, KNOWN_ISSUES cleanup, tag v0.1.0.

## Phase 2 — Realism core (Days 11–30, Dec 30–Jan 18) — gate: v0.2, Jared reviews clips

- [ ] Day 11: Colour pipeline: AgX view transform, exposure in EV, white balance in kelvin; documented defaults.
- [ ] Day 12: Physical camera: shutter angle → Cycles motion blur; ISO-style noise model kept separate for post.
- [ ] Day 13: Depth of field from f-stop + focus distance + focus pull keyframes; Three.js preview approximation.
- [ ] Day 14: PBR material system: material presets (asphalt, concrete, wood, metal, glass, fabric, skin-free) with procedural fallbacks when no textures are cached.
- [ ] Day 15: Lighting presets: HDRI world with rotation/strength, Nishita sky with sun angle by time of day, area lights, practical lights.
- [ ] Day 16: Render quality presets: samples, adaptive sampling, OpenImageDenoise, light paths; time budget per frame for CPU.
- [ ] Day 17: Post stack 1 (ffmpeg/OpenCV): film grain matched to luminance, subtle vignette, lens distortion.
- [ ] Day 18: Post stack 2: chromatic aberration, halation/bloom on highlights, sharpening, LUT-based grade.
- [ ] Day 19: Handheld camera model: noise-driven rotation/translation with amplitude and frequency parameters.
- [ ] Day 20: Realism checker v0: per-clip metrics (noise level by brightness, sharpness, highlight clipping, colour range, motion blur length vs motion, camera shake spectrum); JSON report.
- [ ] Day 21: Reference ranges file (`realism/reference_ranges.json`) seeded from published camera norms (180° shutter, typical grain), to be replaced by study data. **(study)** queue: 10 real-footage street/interior references.
- [ ] Day 22: Checker → actionable warnings ("too clean", "no motion blur", "shake too regular") with fix hints mapped to scene parameters.
- [ ] Day 23: Test scene A: product on tabletop (studio HDRI, glass + metal); iterate until checker passes.
- [ ] Day 24: Test scene B: interior room with window light; iterate.
- [ ] Day 25: Test scene C: outdoor ground + sky at golden hour; iterate.
- [ ] Day 26: Performance: render time per frame benchmarks, frame-skipping preview, resume interrupted renders.
- [ ] Day 27: Asset cache module: content-hash cache dir, licence record per asset (source, licence, URL), procedural/offline fallbacks.
- [ ] Day 28: Poly Haven client via official API (HDRIs, textures, models) with User-Agent, rate limiting, licence capture; skip cleanly if the host is blocked.
- [ ] Day 29: ambientCG client (CC0 PBR textures) same pattern; asset search CLI.
- [ ] Day 30: Review gate **(Jared)**: render 3 sample clips, publish them in a GitHub pre-release v0.2.0, ask Jared what looks fake.

## Phase 3 — Scene recipe library (Days 31–55, Jan 19–Feb 12) — gate: v0.3, 20 recipes

- [ ] Day 31: Recipe format v1: JSON Schema (category, tags, layout, assets, lighting, camera, motion, finish, study notes with YouTube link + timestamp only), validator, docs/recipes.md.
- [ ] Day 32: Recipe → scene file compiler with parameter overrides (time of day, weather, length, camera move).
- [ ] Day 33: Procedural layout helpers: scatter, rows, grids, ground with displacement, road with lanes, room shell with windows.
- [ ] Day 34: Camera move library: dolly in/out, truck, pan, tilt, orbit, crane, drone rise, push-in, handheld walk; each with speed ranges.
- [ ] Day 35: Recipe 1–2: product tabletop, product studio sweep.
- [ ] Day 36: Recipe 3–4: living room day, kitchen.
- [ ] Day 37: Recipe 5–6: office, café interior.
- [ ] Day 38: Recipe 7–8: city street day, city street night. **(study)** queue: street day/night references.
- [ ] Day 39: Recipe 9–10: alley, rooftop.
- [ ] Day 40: Recipe 11–12: forest, open field.
- [ ] Day 41: Recipe 13–14: beach, lake. **(study)** queue: water references.
- [ ] Day 42: Recipe 15–16: sunset sky, fog/overcast.
- [ ] Day 43: Recipe 17–18: parking lot, highway overpass view.
- [ ] Day 44: Recipe 19–20: empty basketball court, party tent / table setup.
- [ ] Day 45: Recipe gallery generator: draft render thumbnail + 2 s preview per recipe into docs/gallery (small files only).
- [ ] Day 46: Recipe test suite: every recipe compiles, validates, renders 2 draft frames in CI.
- [ ] Day 47: Variation system: seeds for layout, asset swaps, weather and time variants per recipe.
- [ ] Day 48: Study data import: parse STUDY_NOTES/*.md into recipe study notes + updated reference ranges.
- [ ] Day 49: Fix pass on the 5 recipes with the worst checker scores.
- [ ] Day 50: Editor: recipe browser panel in Three.js app (list, thumbnail, load into preview).
- [ ] Day 51: Editor: parameter panel (time of day, weather, lens, move, length) bound to the scene file.
- [ ] Day 52: Editor: export scene file and "render" button calling a local render server (FastAPI, localhost only).
- [ ] Day 53: Local render queue: job list, progress, cancel, outputs folder.
- [ ] Day 54: Docs: writing a recipe guide with a worked example.
- [ ] Day 55: Review day: tag v0.3.0 with 20 recipes and the gallery.

## Phase 4 — Motion and life (Days 56–75, Feb 13–Mar 4) — gate: v0.4, Jared reviews clips

- [ ] Day 56: Wind system: foliage sway via shape keys/geometry nodes, strength + gusts; Three.js vertex-shader match.
- [ ] Day 57: Clouds: moving volumetric or HDRI-offset clouds; cloud shadows on ground.
- [ ] Day 58: Water: ocean/lake surface with geometry nodes waves, foam; reflections.
- [ ] Day 59: Rain: particles, wet-surface material switch (roughness/puddles), drops on lens option.
- [ ] Day 60: Snow and dust particles.
- [ ] Day 61: Traffic: cars as CC0 models on lane splines with speed variation, headlights at night.
- [ ] Day 62: Background life without close-up people: distant silhouettes, birds, flags, string lights flicker.
- [ ] Day 63: Light motion: flickering practicals, passing-car light sweeps, sun moving for time-lapse.
- [ ] Day 64: Time-lapse mode (sky + shadows + clouds at speed).
- [ ] Day 65: Handheld/drone shake tuned from study data **(study)** queue: 10 handheld and drone references.
- [ ] Day 66: Rolling shutter and focus breathing options for camera realism.
- [ ] Day 67: Sound bed hook (optional CC0 ambience track per recipe category, silent by default).
- [ ] Day 68: Apply motion features to recipes 1–10.
- [ ] Day 69: Apply motion features to recipes 11–20.
- [ ] Day 70: Recipes 21–23: rain on window, river, waterfall.
- [ ] Day 71: Recipes 24–26: storm sky, snow field, desert.
- [ ] Day 72: Recipes 27–28: night drive, gas station.
- [ ] Day 73: Checker v1: temporal metrics (flicker, motion smoothness, shake spectrum vs reference).
- [ ] Day 74: Fix pass on motion artefacts found by checker v1.
- [ ] Day 75: Review gate **(Jared)**: 5 sample clips in pre-release v0.4.0; ask Jared what looks fake.

## Phase 5 — Text to scene (Days 76–95, Mar 5–24) — gate: v0.5, 40 recipes

- [ ] Day 76: Prompt parser: extract scene type, time, weather, camera move, length, mood from text (own rules, no model download).
- [ ] Day 77: Recipe matcher: tag + keyword scoring (own TF-IDF code), top-3 with reasons; tests with 50 example prompts.
- [ ] Day 78: Parameter filler: map parsed attributes onto recipe parameters with defaults; "can't do" messages for unsupported asks (close-up people, brands, text-heavy scenes).
- [ ] Day 79: Optional LLM planner using the user's own API key (env var), behind the same interface; off by default; no keys in logs.
- [ ] Day 80: `reelforge generate "prompt" --out clip.mp4` end to end.
- [ ] Day 81: Editor: prompt box → matched recipe → preview → render.
- [ ] Day 82: Multi-shot: 2–3 shots per request joined with cuts.
- [ ] Day 83: Recipes 29–30: sports field, stadium seats.
- [ ] Day 84: Recipes 31–32: gym, locker room.
- [ ] Day 85: Recipes 33–34: red carpet, stage.
- [ ] Day 86: Recipes 35–36: drone city, drone coast.
- [ ] Day 87: Recipes 37–38: drone neighbourhood, drone forest.
- [ ] Day 88: Recipes 39–40: hallway, bedroom.
- [ ] Day 89: Aspect ratios and formats: 16:9, 9:16 (Shorts), 1:1; safe framing per recipe.
- [ ] Day 90: Output presets: 1080p24, 1080p30, 720p for drafts; bitrate choices.
- [ ] Day 91: Packaging: Dockerfile (Blender + ffmpeg + app), pip install for the CLI.
- [ ] Day 92: Packaging: macOS guide (Metal GPU rendering), Windows guide.
- [ ] Day 93: Prompt eval set: 100 prompts → expected recipe; matcher accuracy report in CI.
- [ ] Day 94: Fix pass on matcher misses.
- [ ] Day 95: Review day: tag v0.5.0 with 40 recipes.

## Phase 6 — Quality push (Days 96–110, Mar 25–Apr 8) — gate: v0.9, blind test at least 50%

- [ ] Day 96: Benchmark set: 20 prompts covering library scene types; generate ReelForge clips.
- [ ] Day 97: Get matching Wan 2.2 clips from a public Hugging Face Space (720p, 24 fps), store only in the benchmark release, not in git; note model + settings.
- [ ] Day 98: Blind A/B web page (static, GitHub Pages-ready): random pairs, "which looks more real", local results export.
- [ ] Day 99: Run the realism checker on both sets; list the gaps where Wan looks more real.
- [ ] Day 100: Fix pass 1 on the biggest gap.
- [ ] Day 101: Fix pass 2.
- [ ] Day 102: Fix pass 3.
- [ ] Day 103: Recipes 41–46: bridge, driveway, mountain, park, golden hour field, night stars.
- [ ] Day 104: Recipes 47–52: pool, construction site drone, backyard party, hall, track, turntable product.
- [ ] Day 105: Recipes 53–58: desk product, outdoor product, crosswalk, kitchen counter product, clouds time-lapse, neighbourhood street.
- [ ] Day 106: Recipes 59–60 + gallery refresh for all 60.
- [ ] Day 107: AI finish plugin interface: pluggable video-to-video step, a no-op reference plugin, docs for wiring an open model on a GPU machine (not bundled).
- [ ] Day 108: Performance pass: render time per recipe at final quality on CPU vs GPU notes.
- [ ] Day 109: Blind test round with the A/B page **(Jared)**: send Jared the link and instructions for 5+ viewers.
- [ ] Day 110: Review gate: tag v0.9.0, results summary, samples for Jared.

## Phase 7 — Ship (Days 111–120, Apr 9–18) — gate: v1.0 release

- [ ] Day 111: Docs site in docs/ (quick start, recipes, scene format, CLI, editor, FAQ, licences of assets).
- [ ] Day 112: Example gallery page with the 60 recipe previews.
- [ ] Day 113: Install tests from a clean environment (Docker, pip) in CI.
- [ ] Day 114: Security and privacy pass: localhost-only server, no telemetry, no keys in logs, dependency audit.
- [ ] Day 115: Bug bash on KNOWN_ISSUES.md.
- [ ] Day 116: Bug bash 2.
- [ ] Day 117: Launch materials **(Jared)**: README demo GIF, drafted posts in docs/launch/ (not posted).
- [ ] Day 118: Release workflow and CHANGELOG for v1.0.
- [ ] Day 119: Final full test + render of the benchmark set.
- [ ] Day 120: Tag v1.0.0, GitHub release with sample clips; final summary to Jared.
