# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Run Blender as a separate program and get a rendered frame back.

This module never imports ``bpy``. It writes a job file, starts Blender on
``blender_scripts/driver.py`` and reads a result file. The driver loads a *build script*
(a Python file with ``build(params)``) inside Blender, then renders with Cycles on the CPU.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import struct
import subprocess
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from reelforge.tools import ToolStatus, find_tool

SCRIPTS_DIR = Path(__file__).resolve().parent / "blender_scripts"
DRIVER = SCRIPTS_DIR / "driver.py"
SMOKE_SCENE = SCRIPTS_DIR / "smoke_scene.py"
LOG_TAIL_LINES = 30
MAX_SIDE = 16384


class BlenderError(RuntimeError):
    """Blender could not be started, or a job inside it failed. ``log`` is its last output."""

    def __init__(self, message: str, log: str = "") -> None:
        super().__init__(message)
        self.log = log


class BlenderNotFound(BlenderError):
    pass


class BlenderTimeout(BlenderError):
    pass


@dataclass(frozen=True)
class FrameSettings:
    width: int = 960
    height: int = 540
    samples: int = 16
    frame: int = 1
    seed: int = 0
    threads: int = 0  # 0 = all cores

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            if not 1 <= getattr(self, name) <= MAX_SIDE:
                raise ValueError(f"{name} must be between 1 and {MAX_SIDE}")
        if self.samples < 1:
            raise ValueError("samples must be at least 1")
        if self.threads < 0:
            raise ValueError("threads must be 0 (all cores) or more")


@dataclass(frozen=True)
class FrameResult:
    path: Path
    width: int
    height: int
    blender_version: str
    render_seconds: float

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "path": str(self.path)}


def find_blender(env: Mapping[str, str] | None = None) -> ToolStatus:
    """The Blender to use, or :class:`BlenderNotFound` with a hint on how to get one."""
    status = find_tool("blender", env=env)
    if not status.found:
        raise BlenderNotFound(f"Blender not found. {status.hint}")
    if status.problem:
        raise BlenderNotFound(f"{status.problem}. {status.hint}")
    return status


def script_command(blender: ToolStatus, script: Path, args: Sequence[str]) -> list[str]:
    """Command line that runs ``script`` in Blender; the script sees ``args`` after ``--``."""
    if blender.kind == "bpy":
        return [blender.path, "-I", str(script), "--", *args]
    # --factory-startup keeps user add-ons and preferences from changing the render.
    # --python-exit-code only applies to scripts that come after it.
    return [
        blender.path, "-b", "--factory-startup", "--python-exit-code", "1",
        "--python", str(script), "--", *args,
    ]  # fmt: skip


def _kill(proc: subprocess.Popen) -> None:
    """Stop Blender and anything it started."""
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass


def run_process(
    cmd: Sequence[str],
    timeout: float | None = None,
    on_log: Callable[[str], None] | None = None,
) -> tuple[int, str]:
    """Run ``cmd``, passing each output line to ``on_log``. Returns exit code and log tail."""
    tail: deque[str] = deque(maxlen=LOG_TAIL_LINES)
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", start_new_session=os.name == "posix",
        )  # fmt: skip
    except OSError as exc:
        raise BlenderError(f"could not start {cmd[0]}: {exc}") from exc
    timed_out = threading.Event()

    def expire() -> None:
        timed_out.set()
        _kill(proc)

    timer = threading.Timer(timeout, expire) if timeout else None
    if timer:
        timer.daemon = True
        timer.start()
    try:
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                tail.append(line)
                if on_log:
                    on_log(line)
        code = proc.wait()
    except BaseException:  # Ctrl-C or a failing on_log must not leave Blender running
        _kill(proc)
        proc.wait()
        raise
    finally:
        if timer:
            timer.cancel()
        proc.stdout.close()
    log = "\n".join(tail)
    if timed_out.is_set():
        raise BlenderTimeout(f"Blender was stopped after {timeout:g} s", log)
    return code, log


def png_size(path: Path) -> tuple[int, int]:
    """Width and height from a PNG header."""
    with open(path, "rb") as fh:
        head = fh.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a PNG file")
    return struct.unpack(">II", head[16:24])


def render_frame(
    build_script: Path | str,
    out: Path | str,
    settings: FrameSettings | None = None,
    params: Mapping[str, Any] | None = None,
    *,
    blender: ToolStatus | None = None,
    timeout: float | None = 600,
    on_log: Callable[[str], None] | None = None,
) -> FrameResult:
    """Build a scene with ``build_script`` inside Blender and render one frame to ``out`` (PNG).

    ``params`` must be JSON-serialisable and is passed to the script's ``build(params)``.
    ``out`` is only replaced once a complete frame exists.
    """
    settings = settings or FrameSettings()
    build_script = Path(build_script).resolve()
    out = Path(out).resolve()
    if not build_script.is_file():
        raise BlenderError(f"build script not found: {build_script}")
    if out.suffix.lower() != ".png":
        raise ValueError(f"output must be a .png file, got {out.name!r}")
    blender = blender or find_blender()

    with tempfile.TemporaryDirectory(prefix="reelforge-") as tmp:
        job_file, result_file = Path(tmp, "job.json"), Path(tmp, "result.json")
        frame_file = Path(tmp, "frame.png")
        job = {
            "build_script": str(build_script),
            "params": dict(params or {}),
            "settings": asdict(settings),
            "output": str(frame_file),
            "result": str(result_file),
        }
        job_file.write_text(json.dumps(job), encoding="utf-8")
        code, log = run_process(
            script_command(blender, DRIVER, [str(job_file)]), timeout=timeout, on_log=on_log
        )
        try:
            result = json.loads(result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise BlenderError(
                f"Blender stopped without a result (exit code {code}). Last output:\n{log}", log
            ) from None
        if not result["ok"]:
            raise BlenderError(f"{result['error']}\n{result['traceback']}".rstrip(), log)
        try:
            size = png_size(frame_file)
        except (OSError, ValueError) as exc:
            raise BlenderError(f"Blender wrote no usable frame: {exc}", log) from exc
        if size != (settings.width, settings.height):
            raise BlenderError(f"frame is {size[0]}x{size[1]}, not the size asked for", log)
        out.parent.mkdir(parents=True, exist_ok=True)
        partial = out.with_name(f".{out.name}.{os.getpid()}.part")
        try:
            shutil.copyfile(frame_file, partial)
            os.replace(partial, out)
        finally:
            partial.unlink(missing_ok=True)
    return FrameResult(out, *size, result["blender_version"], result["render_seconds"])
