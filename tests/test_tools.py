# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import shutil
from pathlib import Path

import pytest

from reelforge.tools import blender_install_candidates, check_tools, find_tool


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


def test_missing_tools_are_not_ok():
    none = fake_which({})
    for name in ("ffmpeg", "blender"):
        s = find_tool(name, env={}, which=none, runner=lambda c: "", candidates=lambda: [])
        assert not s.found and not s.ok and "Install" in s.hint


def test_blender_found_in_install_folder_when_not_on_path():
    s = find_tool("blender", env={}, which=fake_which({}), runner=lambda c: "Blender 5.3.1",
                  candidates=lambda: [Path("/opt/blender-5.3/blender")])
    assert s.path == str(Path("/opt/blender-5.3/blender")) and s.ok


def test_bad_override_does_not_fall_back():
    s = find_tool("blender", env={"REELFORGE_BLENDER": "/typo"},
                  which=fake_which({"blender": "/usr/bin/blender"}), runner=lambda c: "")
    assert not s.found and "/typo" in s.hint


def test_old_blender_is_a_problem():
    s = find_tool("blender", env={}, which=fake_which({"blender": "/b"}),
                  runner=lambda c: "Blender 4.0.2")
    assert s.found and not s.ok and "4.0.2 is too old" in s.problem


def test_mac_app_bundle_override():
    binary = "/Applications/Blender.app/Contents/MacOS/Blender"
    s = find_tool("blender", env={"REELFORGE_BLENDER": "/Applications/Blender.app/"},
                  which=fake_which({binary: binary}), runner=lambda c: "Blender 5.3.1")
    assert s.path == binary


def test_bpy_python_is_opt_in_and_loses_to_a_blender_override():
    which = fake_which({"/py": "/py", "/b": "/b"})
    env = {"REELFORGE_BPY_PYTHON": "/py"}
    s = find_tool("blender", env=env, which=which, runner=lambda c: "Blender 5.3.1")
    assert (s.kind, s.path, s.ok) == ("bpy", "/py", True)
    broken = find_tool("blender", env=env, which=which, runner=lambda c: "ModuleNotFoundError")
    assert not broken.ok and "cannot import bpy" in broken.problem
    both = find_tool("blender", env={**env, "REELFORGE_BLENDER": "/b"}, which=which,
                     runner=lambda c: "Blender 5.3.1")
    assert both.kind == "cli"


def test_install_candidates_newest_first(tmp_path):
    base = tmp_path / "Blender Foundation"
    for v in ("4.2", "5.10", "5.3"):
        exe = base / f"Blender {v}" / "blender.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
    found = blender_install_candidates("win32", {"ProgramFiles": str(tmp_path)}, tmp_path)
    assert [p.parent.name for p in found] == ["Blender 5.10", "Blender 5.3", "Blender 4.2"]
    app = tmp_path / "Applications/Blender.app/Contents/MacOS/Blender"
    app.parent.mkdir(parents=True)
    app.touch()
    assert app in blender_install_candidates("darwin", {}, tmp_path)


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
