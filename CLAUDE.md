# Build rules for ReelForge

- One ROADMAP.md day per daily run: the FIRST unticked day by day number. Do only that day, fully: real working code with tests, no stubs. If you finish early you may fix KNOWN_ISSUES.md items; do not start the next day.
- The repo is the memory: ROADMAP.md (ticks + notes), CHANGELOG.md, KNOWN_ISSUES.md, STUDY_QUEUE.md.
- ReelForge code is MIT. Only free tools. Blender and ffmpeg are always called as separate programs (subprocess), never linked or vendored. No GPL code copied into the repo. pip `bpy` may be used in tests/CI only.
- No model weights, footage or large assets in git. Assets are downloaded to `assets/cache/` (gitignored) with a licence record; everything must have a procedural/offline fallback when an asset host is blocked.
- YouTube is for studying real footage only: store a link, timestamp and written observations. Never download, save frames from, or ship YouTube content. The cloud workspace cannot reach YouTube: put study items in STUDY_QUEUE.md.
- Realistic close-up people, brands/logos and copyrighted characters are out of scope for recipes.
- The cloud workspace has 2 CPU cores and no GPU: test renders are small (540p or less, few frames, low samples) and must finish within a few minutes. Hot loops go in C or vectorised OpenCV, not pure Python.
- Never commit or log API keys or tokens. The local render server binds to 127.0.0.1 only.
- Quality gate before pushing to main: `ruff check`, `pytest`, editor `npm run build` and `npm test` once they exist, plus a draft render smoke test. If it fails and can't be fixed in the run, push to a branch `day-NNN-<slug>`, leave main untouched, keep the day unticked, log it in KNOWN_ISSUES.md.
- Commits as "Jared Smith <professionaljared2019@gmail.com>", pushed with `git -c push.negotiate=true push`.
- Never publish packages, change repo settings or post anything public. Tags and GitHub pre-releases named in the roadmap are allowed.
