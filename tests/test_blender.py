# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import ast
import json
import sys
import time
from pathlib import Path

import cv2
import pytest

import reelforge.blender as rb
from reelforge.blender import (
    DRIVER,
    SMOKE_SCENE,
    BlenderError,
    BlenderNotFound,
    BlenderTimeout,
    FrameSettings,
    find_blender,
    png_size,
    render_frame,
    render_frames,
    run_process,
    script_command,
)
from reelforge.cli import main
from reelforge.tools import BPY_PYTHON_ENV, ToolStatus

SMALL = FrameSettings(width=192, height=108, samples=4)
PACKAGE = Path(rb.__file__).parent


def fake_blender(tmp_path, body):
    """A stand-in Blender: a Python script that receives the job file as ``job``."""
    script = tmp_path / "fake.py"
    script.write_text(
        "import json, sys\njob = json.load(open(sys.argv[-1]))\n"
        "out = job['frames'][0]['path']\n"
        "def result(**r): json.dump(r, open(job['result'], 'w'))\n" + body
    )
    return script


def render_with_fake(tmp_path, monkeypatch, body, **kwargs):
    fake = fake_blender(tmp_path, body)
    monkeypatch.setattr(
        rb, "script_command", lambda b, s, args: [sys.executable, str(fake), *args]
    )
    status = ToolStatus("blender", "x", "9.9", True, "")
    return render_frame(SMOKE_SCENE, tmp_path / "out.png", SMALL, blender=status, **kwargs)


# --- real renders -------------------------------------------------------------------------


def test_smoke_scene_renders_expected_picture(blender, tmp_path):
    out = tmp_path / "new" / "frame.png"
    lines = []
    result = render_frame(SMOKE_SCENE, out, SMALL, blender=blender, timeout=120,
                          on_log=lines.append)
    assert result.path == out and (result.width, result.height) == (192, 108)
    assert blender.version.startswith(result.blender_version.split()[0])
    assert result.render_seconds > 0 and lines
    img = cv2.imread(str(out)).astype(int)
    assert img.shape == (108, 192, 3)
    cube_b, _, cube_r = img[55:65, 55:65].mean(axis=(0, 1))
    ball_b, _, ball_r = img[55:65, 127:137].mean(axis=(0, 1))
    floor = img[95:105, 90:100].mean(axis=(0, 1))
    assert cube_r > 2 * cube_b
    assert ball_b > 2 * ball_r
    assert floor.max() - floor.min() < 25 and 80 < floor.mean() < 230
    # the sun throws the ball's shadow on the floor to its left
    assert img[70:75, 98:106].mean() < 0.75 * floor.mean()
    assert [p.name for p in out.parent.iterdir()] == ["frame.png"]


def test_same_seed_same_frame_and_params_reach_the_script(blender, tmp_path):
    def shot(name, **params):
        render_frame(SMOKE_SCENE, tmp_path / name, SMALL, params, blender=blender, timeout=120)
        return cv2.imread(str(tmp_path / name)).astype(int)

    first, again = shot("a.png"), shot("b.png")
    assert (first == again).all()
    assert shot("dark.png", sun_strength=0.0).mean() < first.mean() - 20


def test_build_script_error_is_reported_and_old_output_kept(blender, tmp_path):
    script = tmp_path / "bad.py"
    script.write_text("def build(params):\n    raise KeyError('wheel')\n")
    out = tmp_path / "frame.png"
    out.write_bytes(b"previous")
    with pytest.raises(BlenderError, match="KeyError: 'wheel'") as exc:
        render_frame(script, out, SMALL, blender=blender, timeout=120)
    assert "bad.py" in str(exc.value)
    assert out.read_bytes() == b"previous"


@pytest.mark.parametrize(
    ("source", "message"),
    [("x = 1\n", "has no build"), ("def build(params):\n    pass\n", "did not set scene.camera")],
)
def test_incomplete_build_scripts(blender, tmp_path, source, message):
    script = tmp_path / "s.py"
    script.write_text(source)
    with pytest.raises(BlenderError, match=message):
        render_frame(script, tmp_path / "o.png", SMALL, blender=blender, timeout=120)


def test_build_script_can_import_neighbour(blender, tmp_path):
    (tmp_path / "rf_neighbour.py").write_text("MESSAGE = 'found the neighbour'\n")
    script = tmp_path / "s.py"
    script.write_text(
        "import rf_neighbour\ndef build(params):\n    raise ValueError(rf_neighbour.MESSAGE)\n"
    )
    with pytest.raises(BlenderError, match="found the neighbour"):
        render_frame(script, tmp_path / "o.png", SMALL, blender=blender, timeout=120)


def test_cli_smoke(blender, tmp_path, capsys, monkeypatch):
    if blender.problem:
        pytest.skip(blender.problem)
    monkeypatch.delenv("REELFORGE_BLENDER", raising=False)
    monkeypatch.delenv(BPY_PYTHON_ENV, raising=False)
    monkeypatch.setenv(
        BPY_PYTHON_ENV if blender.kind == "bpy" else "REELFORGE_BLENDER", blender.path
    )
    out = tmp_path / "s.png"
    assert main(["smoke", "--out", str(out), "--size", "96x54", "--samples", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["width"] == 96
    assert png_size(out) == (96, 54)


# --- runner behaviour without Blender -----------------------------------------------------


def test_script_command_for_both_kinds():
    cli = script_command(ToolStatus("blender", "/b", "4.2", True, ""), DRIVER, ["j"])
    assert cli[:3] == ["/b", "-b", "--factory-startup"]
    assert cli.index("--python-exit-code") < cli.index("--python")
    assert cli[-3:] == [str(DRIVER), "--", "j"]
    bpy = script_command(ToolStatus("blender", "/py", "5.3", True, "", "bpy"), DRIVER, ["j"])
    assert bpy == ["/py", "-I", str(DRIVER), "--", "j"]


def test_crash_without_result_shows_exit_code_and_log(tmp_path, monkeypatch):
    with pytest.raises(BlenderError, match=r"exit code 7") as exc:
        render_with_fake(tmp_path, monkeypatch, "print('out of memory')\nsys.exit(7)\n")
    assert "out of memory" in exc.value.log


@pytest.mark.parametrize(
    ("write", "message"),
    [
        ("", "no usable frame"),
        ("open(out, 'wb').write(b'not a png')\n", "no usable frame"),
        (
            "import struct; open(out, 'wb').write(b'\\x89PNG\\r\\n\\x1a\\n'"
            " + struct.pack('>I4sII', 13, b'IHDR', 10, 10))\n",
            "10x10",
        ),
    ],
)
def test_claimed_success_without_a_right_frame_fails(tmp_path, monkeypatch, write, message):
    body = write + "result(ok=True, blender_version='x', frame_seconds=[1])\n"
    with pytest.raises(BlenderError, match=message):
        render_with_fake(tmp_path, monkeypatch, body)
    assert not (tmp_path / "out.png").exists()


def test_timeout_stops_the_process_and_its_children(tmp_path, monkeypatch):
    # The child keeps the output pipe open, so this hangs unless the whole group is stopped.
    body = (
        "import subprocess, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print('started', flush=True)\ntime.sleep(60)\n"
    )
    start = time.monotonic()
    with pytest.raises(BlenderTimeout, match="after 1.5 s") as exc:
        render_with_fake(tmp_path, monkeypatch, body, timeout=1.5)
    assert time.monotonic() - start < 20
    assert exc.value.log == "started"


def test_failing_log_callback_does_not_leave_the_process_running():
    def stop(line):
        raise KeyboardInterrupt

    start = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        run_process(
            [sys.executable, "-c", "import time; print(1, flush=True); time.sleep(60)"],
            on_log=stop,
        )
    assert time.monotonic() - start < 20


def test_program_that_cannot_start(tmp_path):
    with pytest.raises(BlenderError, match="could not start"):
        run_process([str(tmp_path / "missing")])


def test_bad_inputs(tmp_path):
    with pytest.raises(BlenderError, match="build script not found"):
        render_frame(tmp_path / "none.py", tmp_path / "o.png")
    with pytest.raises(ValueError, match=r"\.png"):
        render_frame(SMOKE_SCENE, tmp_path / "o.jpg")
    for bad in ({"width": 0}, {"height": 99999}, {"samples": 0}, {"threads": -1}):
        with pytest.raises(ValueError):
            FrameSettings(**bad)


def test_sequence_replaces_old_frames_and_checks_every_new_one(tmp_path, monkeypatch):
    # Only frame 4 is written; the old frame 5 must not pass for a new one.
    body = (
        "import struct; open(out, 'wb').write(b'\\x89PNG\\r\\n\\x1a\\n'"
        " + struct.pack('>I4sII', 13, b'IHDR', 192, 108))\n"
        "print('reelforge-frame 4 0.25')\n"
        "result(ok=True, blender_version='x', frame_seconds=[0.25, 1])\n"
    )
    fake = fake_blender(tmp_path, body)
    monkeypatch.setattr(rb, "script_command", lambda b, s, a: [sys.executable, str(fake), *a])
    status, folder, seen = ToolStatus("blender", "x", "9", True, ""), tmp_path / "f", []

    def run(frames):
        return render_frames(
            SMOKE_SCENE, folder, frames, SMALL, blender=status,
            on_frame=lambda *a: seen.append(a),
        )  # fmt: skip

    result = run(range(4, 5))
    assert result.paths == [folder / "frame_000004.png"] and seen == [(4, 0.25)]
    (folder / "frame_000005.png").write_bytes(result.paths[0].read_bytes())
    with pytest.raises(BlenderError, match="no usable frame 5"):
        run(range(4, 6))
    for bad in (range(0), range(-1, 2), range(0, 9, 2)):
        with pytest.raises(ValueError, match="frames must be"):
            run(bad)


def test_frame_mark_is_the_one_the_driver_prints():
    assert f'FRAME_MARK = "{rb.FRAME_MARK}"' in DRIVER.read_text(encoding="utf-8")


def test_find_blender_explains_a_bad_override():
    with pytest.raises(BlenderNotFound, match="REELFORGE_BLENDER is set to '/no/blender'"):
        find_blender(env={"REELFORGE_BLENDER": "/no/blender"})


def test_cli_smoke_reports_missing_blender(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("REELFORGE_BLENDER", "/no/blender")
    assert main(["smoke", "--out", str(tmp_path / "o.png")]) == 1
    assert "/no/blender" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["smoke", "--size", "big"])


def test_bpy_is_only_imported_by_scripts_that_run_inside_blender():
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        if path.parent.name == "blender_scripts":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            if {n.split(".")[0] for n in names} & {"bpy", "bmesh", "mathutils"}:
                offenders.append(path.name)
    assert offenders == []
