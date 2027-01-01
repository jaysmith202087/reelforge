# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Files that the editor's tests and preview take from the Python and Blender side."""

import importlib.util
import json

import pytest

from reelforge.blender import SCRIPTS_DIR, FrameSettings, render_frame
from reelforge.paths import REPO_ROOT


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def assert_same(a, b, path="fixture"):
    """Equal, except for rounding: trigonometry differs in the last digits between systems."""
    if isinstance(a, dict) and isinstance(b, dict):
        assert a.keys() == b.keys(), path
        for k in a:
            assert_same(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), path
        for n, (x, y) in enumerate(zip(a, b, strict=True)):
            assert_same(x, y, f"{path}[{n}]")
    elif isinstance(a, float) or isinstance(b, float):
        assert a == pytest.approx(b, abs=1e-9, rel=1e-9), path
    else:
        assert a == b, path


def test_parity_fixture_is_up_to_date():
    script = load_script("make_parity_fixture")
    saved = json.loads(script.OUT.read_text(encoding="utf-8"))
    assert_same(saved, script.build())


def test_parity_scenes_are_what_their_group_says():
    fixture = load_script("make_parity_fixture").build()
    for case in fixture["valid"]:
        assert not any(i.startswith("error") for i in case["issues"]), case["name"]
    for case in fixture["invalid"]:
        assert any(i.startswith("error") for i in case["issues"]), case["name"]


def test_sky_table_matches_blenders_sky(blender, tmp_path):
    """Fails when the sky in build_scene.py changes: run scripts/make_sky_table.py again."""
    if int(blender.version.split(".")[0]) < 5:
        pytest.skip("the table is measured with the sky of Blender 5 and newer")
    script = load_script("make_sky_table")
    table = json.loads(script.OUT.read_text(encoding="utf-8"))
    assert {k: table[k] for k in script.GRID} == script.GRID
    sun = 28
    grid = {"sun_elevations": [sun], "elevations": [1, 15, 28, 90], "azimuths": [0, 50, 180]}
    render_frame(
        SCRIPTS_DIR / "sky_table.py", tmp_path / "unused.png", FrameSettings(16, 16, samples=1),
        {**grid, "out": str(tmp_path / "sky.json")}, blender=blender,
    )  # fmt: skip
    measured = json.loads((tmp_path / "sky.json").read_text())["rgb"]
    rows, cols = len(table["elevations"]), len(table["azimuths"])
    saved = []
    for e in grid["elevations"]:
        for a in grid["azimuths"]:
            row = table["sun_elevations"].index(sun) * rows + table["elevations"].index(e)
            start = 3 * (row * cols + table["azimuths"].index(a))
            saved += table["rgb"][start : start + 3]
    assert measured == pytest.approx(saved, rel=0.05)
