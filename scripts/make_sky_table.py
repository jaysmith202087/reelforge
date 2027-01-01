#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Measure Blender's sky and write the table that the Three.js preview draws its sky from.

Run it again after changing the sky in ``blender_scripts/build_scene.py``. Needs Blender 5 or newer.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from reelforge.blender import SCRIPTS_DIR, FrameSettings, render_frame

OUT = Path(__file__).resolve().parent.parent / "editor" / "src" / "sky-table.json"

# Denser where the sky changes quickly: around sunset, near the horizon and near the sun. Every
# sun elevation from 0 up is also a view elevation, so the glow around the sun is not missed.
GRID = {  # fmt: skip
    "sun_elevations": [-12, -6, -3, 0, 3, 7, 15, 28, 45, 65, 90],
    "elevations": [
        -90, -45, -20, -8, -3, -1, 0.25, 1, 3, 5, 7, 11, 15,
        19, 23, 28, 33, 39, 45, 52, 58, 65, 71, 77, 83, 90,
    ],
    "azimuths": [0, 5, 10, 15, 21, 28, 37, 50, 70, 95, 120, 150, 180],
}


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        # The runner always renders one frame; the last panorama's tiny copy is thrown away.
        render_frame(
            SCRIPTS_DIR / "sky_table.py", Path(tmp) / "unused.png",
            FrameSettings(16, 16, samples=1), {**GRID, "out": str(OUT)},
        )  # fmt: skip
    print(f"{OUT}: {OUT.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
