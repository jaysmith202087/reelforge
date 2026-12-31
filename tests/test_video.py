# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Frames to MP4 with a real ffmpeg."""

import subprocess
from fractions import Fraction

import cv2
import numpy as np
import pytest

from reelforge.tools import ToolStatus, find_tool
from reelforge.video import VideoError, encode_frames, frame_rate

needs_ffmpeg = pytest.mark.skipif(not find_tool("ffmpeg").found, reason="no ffmpeg")


def write_frames(folder, frames, size=(64, 48)):
    """Flat frames that get brighter by 8 with every frame number."""
    folder.mkdir(parents=True, exist_ok=True)
    for n in frames:
        image = np.full((size[1], size[0], 3), 40 + 8 * n, np.uint8)
        cv2.imwrite(str(folder / f"frame_{n:06d}.png"), image)


def read_video(path):
    video = cv2.VideoCapture(str(path))
    frames = []
    while (got := video.read())[0]:
        frames.append(got[1])
    return frames, video.get(cv2.CAP_PROP_FPS)


@needs_ffmpeg
def test_every_frame_in_order_with_the_right_speed(tmp_path):
    folder = tmp_path / "100% %d"  # must not be read as a file pattern
    write_frames(folder, range(9))
    out = tmp_path / "new" / "clip.mp4"
    result = encode_frames(folder, range(2, 8), 23.976, out)
    frames, fps = read_video(out)
    assert (result.path, result.frames) == (out, 6) and len(frames) == 6
    assert fps == pytest.approx(24000 / 1001, abs=1e-3)
    assert [f.mean() for f in frames] == pytest.approx([40 + 8 * n for n in range(2, 8)], abs=3)
    assert [p.name for p in out.parent.iterdir()] == ["clip.mp4"]


@needs_ffmpeg
def test_colours_survive(tmp_path):
    image = np.zeros((64, 96, 3), np.uint8)
    colours = [(30, 40, 200), (40, 180, 60), (190, 70, 30)]
    for n, colour in enumerate(colours):
        image[:, 32 * n : 32 * (n + 1)] = colour
    cv2.imwrite(str(tmp_path / "frame_000000.png"), image)
    out = tmp_path / "c.mp4"
    encode_frames(tmp_path, range(1), 24, out)
    # Decoded by ffmpeg itself, which follows the colour tags in the file.
    ffmpeg = find_tool("ffmpeg").path
    raw = subprocess.run(
        [ffmpeg, "-loglevel", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    got = np.frombuffer(raw, np.uint8).reshape(64, 96, 3)
    for n, colour in enumerate(colours):
        assert got[20:44, 32 * n + 10 : 32 * n + 22].mean((0, 1)) == pytest.approx(colour, abs=5)


@needs_ffmpeg
def test_failure_keeps_the_old_video(tmp_path):
    write_frames(tmp_path, range(2))
    (tmp_path / "frame_000001.png").write_bytes(
        (tmp_path / "frame_000001.png").read_bytes()[:40]
    )  # the header is fine, the picture is not
    out = tmp_path / "v" / "c.mp4"
    out.parent.mkdir()
    out.write_bytes(b"previous")
    with pytest.raises(VideoError, match="ffmpeg"):
        encode_frames(tmp_path, range(2), 24, out)
    assert out.read_bytes() == b"previous" and len(list(out.parent.iterdir())) == 1


def test_unusable_frames_are_refused(tmp_path):
    out = tmp_path / "c.mp4"
    write_frames(tmp_path, (0, 2))
    with pytest.raises(VideoError, match="frame 1 cannot be used"):
        encode_frames(tmp_path, range(3), 24, out)
    write_frames(tmp_path, (1,), size=(32, 32))
    with pytest.raises(VideoError, match="different sizes"):
        encode_frames(tmp_path, range(3), 24, out)
    write_frames(tmp_path, (5,), size=(33, 32))
    with pytest.raises(VideoError, match="even width and height"):
        encode_frames(tmp_path, range(5, 6), 24, out)
    with pytest.raises(ValueError, match=r"\.mp4"):
        encode_frames(tmp_path, range(1), 24, tmp_path / "c.mov")
    with pytest.raises(ValueError, match="run of numbers"):
        encode_frames(tmp_path, range(0), 24, out)


def test_ffmpeg_that_cannot_start(tmp_path):
    write_frames(tmp_path, (0,))
    broken = ToolStatus("ffmpeg", str(tmp_path / "gone"), None, True, "")
    with pytest.raises(VideoError, match="could not start"):
        encode_frames(tmp_path, range(1), 24, tmp_path / "c.mp4", ffmpeg=broken)


def test_frame_rate():
    assert frame_rate(24) == 24 and frame_rate(12.5) == Fraction(25, 2)
    assert frame_rate(23.976) == frame_rate(24000 / 1001) == Fraction(24000, 1001)
    assert frame_rate(29.97) == Fraction(30000, 1001) and frame_rate(59.94).denominator == 1001
    assert frame_rate(1) == 1
