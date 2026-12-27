# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import shutil

import pytest

from reelforge.tools import check_tools, find_tool


def fake_which(table):
    return lambda name: table.get(name)


def test_blender_version_parsed():
    s = find_tool(
        "blender",
        env={},
        which=fake_which({"blender": "/opt/blender"}),
        runner=lambda cmd: "Blender 4.2.3 LTS\n\tbuild date: x",
    )
    assert s.found and s.version == "4.2.3" and s.ok


def test_env_override_used():
    seen = []

    def which(name):
        seen.append(name)
        return name

    s = find_tool("ffmpeg", env={"REELFORGE_FFMPEG": "/x/ffmpeg"}, which=which,
                  runner=lambda c: "ffmpeg version n7.1 Copyright")
    assert seen == ["/x/ffmpeg"] and s.version == "7.1"


def test_missing_required_vs_optional():
    none = fake_which({})
    ff = find_tool("ffmpeg", env={}, which=none, runner=lambda c: "")
    bl = find_tool("blender", env={}, which=none, runner=lambda c: "")
    assert not ff.found and not ff.ok
    assert not bl.found and bl.ok  # optional until the Day 3 runner lands


def test_runner_failure_keeps_path():
    def boom(cmd):
        raise OSError("nope")

    s = find_tool("ffmpeg", env={}, which=fake_which({"ffmpeg": "/f"}), runner=boom)
    assert s.found and s.version is None


def test_unknown_tool():
    with pytest.raises(ValueError):
        find_tool("maya")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_real_ffmpeg_detected():
    ff = next(s for s in check_tools() if s.name == "ffmpeg")
    assert ff.found and ff.version
