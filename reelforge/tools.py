# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Discover the external programs ReelForge drives.

Blender and ffmpeg are always run as separate programs (subprocess). ReelForge never
links or vendors them. ``REELFORGE_BLENDER`` and ``REELFORGE_FFMPEG`` override lookup.

For tests and CI only, ``REELFORGE_BPY_PYTHON`` may name a Python interpreter that has the
pip ``bpy`` module. It is also only ever run as a separate process.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

ENV_OVERRIDES = {"blender": "REELFORGE_BLENDER", "ffmpeg": "REELFORGE_FFMPEG"}
VERSION_ARGS = {"blender": ["-b", "--version"], "ffmpeg": ["-version"]}
VERSION_RE = {
    "blender": re.compile(r"Blender\s+(\d+\.\d+(?:\.\d+)?)"),
    "ffmpeg": re.compile(r"ffmpeg version\s+n?([0-9][^\s]*)"),
}
REQUIRED = {"blender": True, "ffmpeg": True}
BPY_PYTHON_ENV = "REELFORGE_BPY_PYTHON"
BPY_VERSION_ARGS = ["-I", "-c", "import bpy; print('Blender', bpy.app.version_string)"]
MIN_BLENDER = (4, 2)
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
    kind: str = "cli"  # "cli" = the program itself, "bpy" = a Python with pip bpy (tests/CI)
    problem: str | None = None  # found, but not usable (for example too old)

    @property
    def found(self) -> bool:
        return self.path is not None

    @property
    def ok(self) -> bool:
        return (self.found and not self.problem) or not self.required


Runner = Callable[[list[str]], str]


def _default_runner(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    return (proc.stdout or "") + (proc.stderr or "")


def version_tuple(version: str | None) -> tuple[int, ...]:
    """``"4.2.3 LTS"`` -> ``(4, 2, 3)``; an unknown version gives ``()``."""
    m = re.match(r"\d+(?:\.\d+)*", version or "")
    return tuple(int(n) for n in m.group(0).split(".")) if m else ()


def blender_install_candidates(
    platform: str = sys.platform,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> list[Path]:
    """Places Blender is usually installed when it is not on PATH, newest version first."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else home

    def newest(base: Path, pattern: str) -> list[Path]:
        def key(p: Path) -> tuple[int, ...]:
            m = re.search(r"\d+(?:\.\d+)+", str(p.relative_to(base)))
            return version_tuple(m.group(0)) if m else ()

        return sorted(base.glob(pattern), key=key, reverse=True) if base.is_dir() else []

    if platform == "darwin":
        inner = "Contents/MacOS/Blender"
        return [
            p
            for apps in (Path("/Applications"), home / "Applications")
            for p in newest(apps, f"Blender*.app/{inner}")
        ]
    if platform.startswith("win"):
        root = env.get("ProgramFiles") or env.get("PROGRAMFILES") or r"C:\Program Files"
        return newest(Path(root) / "Blender Foundation", "Blender*/blender.exe")
    return [
        *newest(Path("/opt"), "blender*/blender"),
        *newest(home, "blender*/blender"),
        *(p for p in (Path("/snap/bin/blender"),) if p.exists()),
    ]


def _resolve_override(name: str, value: str, which: Callable[[str], str | None]) -> str | None:
    if name == "blender" and value.rstrip("/").endswith(".app"):
        value = value.rstrip("/") + "/Contents/MacOS/Blender"
    return which(value)


def find_tool(
    name: str,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: Runner = _default_runner,
    candidates: Callable[[], list[Path]] = blender_install_candidates,
) -> ToolStatus:
    """Locate ``name`` (``blender`` or ``ffmpeg``) and read its version.

    An environment override that does not resolve counts as missing: silently using another
    copy would hide the mistake. For Blender the order is ``REELFORGE_BLENDER``,
    ``REELFORGE_BPY_PYTHON``, PATH, then the usual install folders.
    """
    if name not in ENV_OVERRIDES:
        raise ValueError(f"unknown tool: {name}")
    env = os.environ if env is None else env
    kind, hint, version_args = "cli", HINTS[name], VERSION_ARGS[name]
    source = ENV_OVERRIDES[name]
    override = env.get(source)
    if name == "blender" and not override and env.get(BPY_PYTHON_ENV):
        kind, version_args, source = "bpy", BPY_VERSION_ARGS, BPY_PYTHON_ENV
        override = env[BPY_PYTHON_ENV]
    if override:
        path = _resolve_override(name, override, which)
        if path is None:
            hint = f"{source} is set to {override!r}, which is not a program. Fix or unset it."
    else:
        path = which(name)
        if path is None and name == "blender":
            path = next((str(p) for p in candidates()), None)

    version = problem = None
    if path:
        try:
            out = runner([path, *version_args])
        except (OSError, subprocess.SubprocessError):
            out = ""
        m = VERSION_RE[name].search(out)
        version = m.group(1) if m else None
        if name == "blender":
            if kind == "bpy" and version is None:
                problem = f"{path} cannot import bpy"
            elif version and version_tuple(version)[:2] < MIN_BLENDER:
                need = ".".join(map(str, MIN_BLENDER))
                problem = f"Blender {version} is too old, {need} or newer is needed"
    return ToolStatus(name, path, version, REQUIRED[name], hint, kind, problem)


def check_tools(**kwargs) -> list[ToolStatus]:
    return [find_tool(n, **kwargs) for n in ENV_OVERRIDES]
