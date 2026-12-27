# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import json
import subprocess
import sys

import pytest

from reelforge import __version__
from reelforge.cli import main


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help(capsys):
    assert main([]) == 0
    assert "doctor" in capsys.readouterr().out


def test_paths_json(capsys):
    assert main(["paths", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["cache"].endswith("cache")
    assert set(data) >= {"root", "recipes", "cache", "renders", "editor"}


def test_doctor_json_lists_tools(capsys):
    code = main(["doctor", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert {d["name"] for d in data} == {"blender", "ffmpeg"}
    ffmpeg = next(d for d in data if d["name"] == "ffmpeg")
    assert code == (0 if ffmpeg["found"] else 1)


def test_python_dash_m():
    out = subprocess.run(
        [sys.executable, "-m", "reelforge", "--version"], capture_output=True, text=True
    )
    assert out.returncode == 0
    assert out.stdout.strip() == f"reelforge {__version__}"
