# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Render a ReelForge scene file with Blender."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reelforge.blender import SCRIPTS_DIR, FrameResult, FrameSettings, render_frame
from reelforge.gltf_prep import prepare_gltf
from reelforge.scene_file import Issue, SceneFileError, load_scene_issues, resolve_uri
from reelforge.tools import ToolStatus

BUILD_SCENE = SCRIPTS_DIR / "build_scene.py"


@dataclass(frozen=True)
class StillResult:
    frame: FrameResult
    warnings: list[Issue]  # for example an asset that was replaced by its fallback


def build_params(
    scene: dict[str, Any], base: Path, work: Path, cache: Path | None = None
) -> dict[str, Any]:
    """Parameters for ``blender_scripts/build_scene.py``.

    ``scene`` must come from ``load_scene`` and ``base`` is its folder. Cleaned glTF copies go
    to ``work``, which has to exist until Blender is done.
    """
    gltf = None
    if "gltf" in scene:
        prepared = prepare_gltf(resolve_uri(scene["gltf"]["uri"], base, cache), work, "scene")
        gltf = {"path": str(prepared.path), "nodes": prepared.nodes}
    files: dict[str, str | None] = {}
    for n, asset in enumerate(scene["assets"]):
        path = resolve_uri(asset["uri"], base, cache)
        if not path.is_file():
            files[asset["id"]] = None  # the builder uses the fallback
        elif asset["type"] == "model":
            files[asset["id"]] = str(prepare_gltf(path, work, f"model{n}").path)
        else:
            files[asset["id"]] = str(path)
    return {"scene": scene, "gltf": gltf, "files": files}


def render_still(
    scene_path: Path | str,
    out: Path | str,
    *,
    scale: float = 1.0,
    samples: int = 32,
    threads: int = 0,
    cache: Path | None = None,
    blender: ToolStatus | None = None,
    timeout: float | None = 600,
    on_log: Callable[[str], None] | None = None,
) -> StillResult:
    """Render the first frame of a scene file to ``out`` (PNG).

    ``scale`` shrinks or enlarges the clip size and keeps the framing. Raises
    :class:`SceneFileError` for a bad scene and ``BlenderError`` if rendering fails.
    """
    if not 0 < scale <= 16:
        raise ValueError("scale must be more than 0 and at most 16")
    scene_path = Path(scene_path)
    scene, issues = load_scene_issues(scene_path, cache=cache)
    clip = scene["clip"]
    settings = FrameSettings(
        width=max(1, round(clip["width"] * scale)),
        height=max(1, round(clip["height"] * scale)),
        samples=samples,
        seed=scene["seed"],
        threads=threads,
    )
    with tempfile.TemporaryDirectory(prefix="reelforge-scene-") as work:
        try:
            params = build_params(scene, scene_path.parent, Path(work), cache)
        except (OSError, ValueError) as exc:
            raise SceneFileError(f"{scene_path}: {exc}") from exc
        frame = render_frame(
            BUILD_SCENE, out, settings, params, blender=blender, timeout=timeout, on_log=on_log
        )
    return StillResult(frame, issues)
