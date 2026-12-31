# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Turn rendered frames into a video by running ffmpeg as a separate program."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from reelforge.blender import frame_path, png_size
from reelforge.tools import ToolStatus, find_tool

NTSC_RATES = (24, 30, 48, 60, 120, 240)  # times 1000/1001 in broadcast video
CRF = 16  # near-lossless to the eye; output presets come later


class VideoError(RuntimeError):
    """ffmpeg is missing or failed."""


@dataclass(frozen=True)
class VideoResult:
    path: Path
    frames: int
    fps: float


def find_ffmpeg() -> ToolStatus:
    status = find_tool("ffmpeg")
    if not status.found:
        raise VideoError(f"ffmpeg not found. {status.hint}")
    return status


def frame_rate(fps: float) -> Fraction:
    """``fps`` as the exact fraction players expect: 23.976 and 29.97 are 24000/1001, 30000/1001."""
    ntsc = Fraction(round(fps) * 1000, 1001)
    if round(fps) in NTSC_RATES and abs(fps - ntsc) < 0.002:
        return ntsc
    return Fraction(fps).limit_denominator(1000)


def check_video_path(out: Path | str) -> Path:
    out = Path(out).resolve()
    if out.suffix.lower() != ".mp4":
        raise ValueError(f"output must be a .mp4 file, got {out.name!r}")
    return out


def encode_frames(
    folder: Path | str,
    frames: range,
    fps: float,
    out: Path | str,
    *,
    ffmpeg: ToolStatus | None = None,
    timeout: float | None = None,
) -> VideoResult:
    """Encode ``frame_000000.png``... from ``folder`` to an H.264 MP4 that plays anywhere.

    ``frames`` are the numbers to use, in a row. All frames must have the same, even size.
    ``out`` is only replaced once the whole video is written.
    """
    folder, out = Path(folder).resolve(), check_video_path(out)
    if not frames or frames.step != 1:
        raise ValueError("frames must be a run of numbers")
    # ffmpeg would quietly end the video at a missing frame and rescale one of another size.
    sizes = set()
    for n in frames:
        try:
            sizes.add(png_size(frame_path(folder, n)))
        except (OSError, ValueError) as exc:
            raise VideoError(f"frame {n} cannot be used: {exc}") from exc
    if len(sizes) != 1:
        raise VideoError(f"the frames have different sizes: {sorted(sizes)}")
    width, height = sizes.pop()
    if width % 2 or height % 2:
        raise VideoError(f"H.264 needs an even width and height, the frames are {width}x{height}")

    ffmpeg = ffmpeg or find_ffmpeg()
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(f".{out.name}.{os.getpid()}.part")
    cmd = [
        ffmpeg.path, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "image2", "-framerate", str(frame_rate(fps)), "-start_number", str(frames[0]),
        "-i", "frame_%06d.png",  # relative, because a % in the folder name would be a pattern
        "-frames:v", str(len(frames)),
        # Without this ffmpeg uses the old SD colour matrix and players show shifted colours.
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-color_range", "tv",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(CRF),
        "-movflags", "+faststart", "-progress", "pipe:1", "-f", "mp4", str(partial),
    ]  # fmt: skip
    try:
        try:
            proc = subprocess.run(
                cmd, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
            )  # fmt: skip
        except OSError as exc:
            raise VideoError(f"could not start {ffmpeg.path}: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise VideoError(f"ffmpeg was stopped after {timeout:g} s") from exc
        if proc.returncode:
            raise VideoError(f"ffmpeg failed (exit code {proc.returncode}): {proc.stderr.strip()}")
        written = re.findall(r"^frame=\s*(\d+)", proc.stdout, re.MULTILINE)
        if not written or int(written[-1]) != len(frames):
            raise VideoError(
                f"ffmpeg wrote {written[-1] if written else 0} of {len(frames)} frames: "
                f"{proc.stderr.strip()}"
            )
        os.replace(partial, out)
    finally:
        partial.unlink(missing_ok=True)
    return VideoResult(out, len(frames), float(frame_rate(fps)))
