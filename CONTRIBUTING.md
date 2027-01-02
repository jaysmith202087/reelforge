# Contributing to ReelForge

Thanks for helping. ReelForge is MIT-licensed; by contributing you agree your work is released under the MIT licence.

## Layout

| Path | What lives there |
|------|------------------|
| `reelforge/` | Python package: CLI, scene file tools, Blender runner, post, realism checker |
| `editor/` | Three.js preview/editor (Vite + TypeScript) |
| `recipes/` | Scene recipes (JSON) |
| `examples/` | Example scene files |
| `assets/` | Asset tooling; downloaded assets go to `assets/cache/` (gitignored) with a licence record |
| `docs/` | Documentation |
| `scripts/` | Repo maintenance scripts (e.g. `check_headers.py`) |
| `tests/` | Python tests |

## Setup

```bash
python -m pip install -e ".[dev]"
reelforge doctor            # checks for Blender and ffmpeg
cd editor && npm install
playwright install chromium # for the tests that compare the viewer with Blender
```

## Quality gate (run before every push)

```bash
ruff check .
python scripts/check_headers.py   # every source file starts with the MIT SPDX header
pytest
reelforge smoke                   # renders one small frame with Blender
reelforge render examples/scenes/courtyard.scene.json --scale 0.25 --samples 4 --frames 0-3
cd editor && npm run build && npm test
```

Without Blender installed, `pip install -e ".[dev,bpy]"` (Python 3.13) and set
`REELFORGE_BPY_PYTHON` to that Python; see [docs/blender-runner.md](docs/blender-runner.md).

The editor repeats some Python code in TypeScript. If a test says that the parity fixture or the sky
table is out of date, see the end of [docs/editor.md](docs/editor.md).

## Rules

- **Licensing.** Blender (GPL) and ffmpeg are always called as separate programs via `subprocess`, never linked or vendored. Only the scripts in `reelforge/blender_scripts/`, which run inside Blender, import `bpy`; a test checks this. Do not copy GPL code into the repo. The pip `bpy` module may be used in tests/CI only.
- **Headers.** New `.py`/`.ts` files start with:
  `SPDX-License-Identifier: MIT` and `Copyright (c) 2026 Jared Smith and ReelForge contributors` (in a comment). `python scripts/check_headers.py --fix` adds them.
- **Assets.** No footage, model weights or large binaries in git. Assets are fetched on demand into `assets/cache/` with a licence record (source, licence, URL); every asset use needs a procedural/offline fallback.
- **Reference footage.** YouTube is for studying real footage only: keep a link, a timestamp and written observations. Never download, store frames from, or ship it.
- **Scope.** Recipes do not include realistic close-up people, brands/logos or copyrighted characters.
- **Performance.** Per-pixel work goes in vectorised NumPy/OpenCV or C, not Python loops. Test renders stay at 540p or less with few frames and low samples.
- **Security.** Never commit API keys or tokens. Local servers bind to `127.0.0.1` only.
