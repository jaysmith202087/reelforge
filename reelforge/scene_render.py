# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Render a ReelForge scene file with Blender."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reelforge.blender import (
    SCRIPTS_DIR,
    FrameResult,
    FrameSettings,
    SequenceResult,
    render_frame,
    render_frames,
)
from reelforge.gltf_prep import prepare_gltf
from reelforge.scene_file import Issue, SceneFileError, frame_count, load_scene_issues, resolve_uri
from reelforge.tools import ToolStatus
from reelforge.video import check_video_path, encode_frames, find_ffmpeg

BUILD_SCENE = SCRIPTS_DIR / "build_scene.py"


@dataclass(frozen=True)
class StillResult:
    frame: FrameResult
    warnings: list[Issue]  # for example an asset that was replaced by its fallback


@dataclass(frozen=True)
class ClipResult:
    path: Path
    fps: float
    sequence: SequenceResult
    warnings: list[Issue]

    def as_dict(self) -> dict[str, Any]:
        seq = self.sequence
        return {
            "path": str(self.path),
            "width": seq.width,
            "height": seq.height,
            "fps": self.fps,
            "first_frame": seq.frames[0],
            "frames": len(seq.frames),
            "blender_version": seq.blender_version,
            "render_seconds": round(seq.render_seconds, 3),
            "warnings": [i.as_dict() for i in self.warnings],
        }


def build_params(
    scene: dict[str, Any],
    base: Path,
    work: Path,
    cache: Path | None = None,
    frames: range = range(1),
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
    return {"scene": scene, "gltf": gltf, "files": files, "frames": [frames[0], frames[-1]]}


def _load(scene_path: Path, cache: Path | None, scale: float) -> tuple[dict, list[Issue]]:
    if not 0 < scale <= 16:
        raise ValueError("scale must be more than 0 and at most 16")
    return load_scene_issues(scene_path, cache=cache)


@contextmanager
def _params(
    scene_path: Path, scene: dict[str, Any], cache: Path | None, frames: range
) -> Iterator[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="reelforge-scene-") as work:
        try:
            params = build_params(scene, scene_path.parent, Path(work), cache, frames)
        except (OSError, ValueError) as exc:
            raise SceneFileError(f"{scene_path}: {exc}") from exc
        yield params


def render_still(
    scene_path: Path | str,
    out: Path | str,
    *,
    frame: int = 0,
    scale: float = 1.0,
    samples: int = 32,
    threads: int = 0,
    cache: Path | None = None,
    blender: ToolStatus | None = None,
    timeout: float | None = 600,
    on_log: Callable[[str], None] | None = None,
) -> StillResult:
    """Render one frame of a scene file to ``out`` (PNG), by default the first.

    It is the same picture that frame has in the clip. ``scale`` shrinks or enlarges the clip
    size and keeps the framing. Raises :class:`SceneFileError` for a bad scene and
    ``BlenderError`` if rendering fails.
    """
    scene_path = Path(scene_path)
    scene, issues = _load(scene_path, cache, scale)
    clip, total = scene["clip"], frame_count(scene)
    if not 0 <= frame < total:
        raise ValueError(f"frame must be from 0 to {total - 1}, got {frame}")
    settings = FrameSettings(
        width=max(1, round(clip["width"] * scale)),
        height=max(1, round(clip["height"] * scale)),
        samples=samples,
        frame=frame,
        seed=scene["seed"],
        threads=threads,
    )
    with _params(scene_path, scene, cache, range(frame, frame + 1)) as params:
        result = render_frame(
            BUILD_SCENE, out, settings, params, blender=blender, timeout=timeout, on_log=on_log
        )
    return StillResult(result, issues)


def _even(pixels: float) -> int:
    return max(2, 2 * round(pixels / 2))


def render_clip(
    scene_path: Path | str,
    out: Path | str,
    *,
    frames: range | None = None,
    scale: float = 1.0,
    samples: int = 32,
    threads: int = 0,
    frames_dir: Path | str | None = None,
    cache: Path | None = None,
    blender: ToolStatus | None = None,
    timeout: float | None = None,
    on_log: Callable[[str], None] | None = None,
    on_frame: Callable[[int, float], None] | None = None,
) -> ClipResult:
    """Render a scene file to ``out`` (MP4).

    ``frames`` picks part of the clip, for example ``range(24, 48)``. The PNG frames go to
    ``frames_dir`` and stay there; without it they are temporary. ``scale`` is as in
    :func:`render_still`, rounded to an even size for H.264. ``timeout`` limits the Blender run.
    """
    scene_path = Path(scene_path)
    out = check_video_path(out)
    scene, issues = _load(scene_path, cache, scale)
    clip, total = scene["clip"], frame_count(scene)
    frames = range(total) if frames is None else frames
    if not frames or frames.step != 1 or frames[0] < 0 or frames[-1] >= total:
        raise ValueError(f"frames must be inside 0 to {total - 1}")
    ffmpeg = find_ffmpeg()  # before the long part, not after it
    settings = FrameSettings(
        width=_even(clip["width"] * scale),
        height=_even(clip["height"] * scale),
        samples=samples,
        seed=scene["seed"],
        threads=threads,
    )
    with (
        tempfile.TemporaryDirectory(prefix="reelforge-frames-") as tmp,
        _params(scene_path, scene, cache, frames) as params,
    ):
        sequence = render_frames(
            BUILD_SCENE, frames_dir or tmp, frames, settings, params,
            blender=blender, timeout=timeout, on_log=on_log, on_frame=on_frame,
        )  # fmt: skip
        video = encode_frames(sequence.folder, frames, clip["fps"], out, ffmpeg=ffmpeg)
    return ClipResult(video.path, video.fps, sequence, issues)
