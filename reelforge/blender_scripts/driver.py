# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Runs INSIDE Blender, started by ``reelforge.blender``. Do not import from ReelForge.

Usage: ``blender -b --python driver.py -- job.json``. Starts from an empty scene, calls
``build(params)`` from the job's build script, renders one frame and writes a result file.
"""

import importlib.util
import json
import os
import sys
import time
import traceback

import bpy


def load_build(path):
    # Lets a build script import helper files that sit next to it.
    sys.path.append(os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("reelforge_build", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "build", None)):
        raise RuntimeError(f"{os.path.basename(path)} has no build(params) function")
    return module.build


def apply_settings(scene, s):
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = s["width"], s["height"], 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.threads_mode = "FIXED" if s["threads"] else "AUTO"
    if s["threads"]:
        r.threads = s["threads"]
    c = scene.cycles
    c.device = "CPU"
    c.samples = s["samples"]
    c.seed = s["seed"]
    c.use_denoising = False  # Day 16 adds denoising; some builds ship without it


def run(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    load_build(job["build_script"])(job["params"])
    scene = bpy.context.scene
    if scene.camera is None:
        raise RuntimeError("the build script did not set scene.camera")
    apply_settings(scene, job["settings"])
    scene.frame_set(job["settings"]["frame"])
    scene.render.filepath = job["output"]
    start = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    return {
        "ok": True,
        "blender_version": bpy.app.version_string,
        "render_seconds": round(time.perf_counter() - start, 3),
    }


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        job = json.load(fh)
    try:
        result = run(job)
    except (Exception, SystemExit) as exc:
        result = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }
    with open(job["result"], "w", encoding="utf-8") as fh:
        json.dump(result, fh)
    if not result["ok"]:
        sys.exit(1)


main()
