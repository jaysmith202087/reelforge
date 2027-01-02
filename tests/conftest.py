# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Fixtures that render with whatever Blender the machine has.

Render tests run once per available kind ("bpy" and "cli") and skip the missing ones. Set
``REELFORGE_REQUIRE_RENDER=bpy`` (or ``cli``, or both with a comma) to fail instead of skip.
``viewer`` in that list does the same for the browser that ``test_parity.py`` needs.
"""

import importlib.util
import os
import sys

import pytest

from reelforge.tools import BPY_PYTHON_ENV, find_tool


@pytest.fixture(scope="session", params=["bpy", "cli"])
def blender(request):
    kind = request.param
    if kind == "bpy":
        python = os.environ.get(BPY_PYTHON_ENV)
        if not python and importlib.util.find_spec("bpy"):  # finds it without importing it
            python = sys.executable
        status = find_tool("blender", env={BPY_PYTHON_ENV: python}) if python else None
        usable = status is not None and status.found and not status.problem
    else:
        env = {k: v for k, v in os.environ.items() if k != BPY_PYTHON_ENV}
        status = find_tool("blender", env=env)
        # A distro Blender older than MIN_BLENDER still exercises the real command line.
        usable = status.version is not None
    if not usable:
        if kind in os.environ.get("REELFORGE_REQUIRE_RENDER", "").split(","):
            pytest.fail(f"REELFORGE_REQUIRE_RENDER asks for {kind}, but it is not available")
        pytest.skip(f"no Blender of kind {kind!r}")
    return status
