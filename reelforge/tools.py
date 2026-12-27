# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Discover the external programs ReelForge drives.

Blender and ffmpeg are always run as separate programs (subprocess). ReelForge never
links or vendors them. ``REELFORGE_BLENDER`` and ``REELFORGE_FFMPEG`` override lookup.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

ENV_OVERRIDES = {"blender": "REELFORGE_BLENDER", "ffmpeg": "REELFORGE_FFMPEG"}
VERSION_ARGS = {"blender": ["-b", "--version"], "ffmpeg": ["-version"]}
VERSION_RE = {
    "blender": re.compile(r"Blender\s+(\d+\.\d+(?:\.\d+)?)"),
    "ffmpeg": re.compile(r"ffmpeg version\s+n?([0-9][^\s]*)"),
}
REQUIRED = {"blender": False, "ffmpeg": True}
HINTS = {
    "blender": "Install Blender 4.2+ (https://www.blender.org/download/) or set REELFORGE_BLENDER.",
    "ffmpeg": "Install ffmpeg (https://ffmpeg.org/download.html) or set REELFORGE_FFMPEG.",
}


@dataclass(frozen=True)
class ToolStatus:
    name: str
    path: str | None
    version: str | None
    required: bool
    hint: str

    @property
    def found(self) -> bool:
        return self.path is not None

    @property
    def ok(self) -> bool:
        return self.found or not self.required


Runner = Callable[[list[str]], str]


def _default_runner(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    return (proc.stdout or "") + (proc.stderr or "")


def find_tool(
    name: str,
    env: dict[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: Runner = _default_runner,
) -> ToolStatus:
    """Locate ``name`` (``blender`` or ``ffmpeg``) and read its version."""
    if name not in ENV_OVERRIDES:
        raise ValueError(f"unknown tool: {name}")
    env = os.environ if env is None else env
    override = env.get(ENV_OVERRIDES[name])
    path = which(override) if override else which(name)
    version = None
    if path:
        try:
            out = runner([path, *VERSION_ARGS[name]])
        except (OSError, subprocess.SubprocessError):
            out = ""
        m = VERSION_RE[name].search(out)
        version = m.group(1) if m else None
    return ToolStatus(name, path, version, REQUIRED[name], HINTS[name])


def check_tools(**kwargs) -> list[ToolStatus]:
    return [find_tool(n, **kwargs) for n in ENV_OVERRIDES]
