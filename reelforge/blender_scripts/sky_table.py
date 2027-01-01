# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Measures the sky that ``build_scene.py`` renders, for the Three.js preview.

Started by ``scripts/make_sky_table.py``. Writes a JSON file to ``params["out"]`` with the linear
sky colour at strength 1 on a grid of sun height, view height and angle around from the sun.
The sky is the same on both sides of the sun, so only one side is stored.
"""

import json
import math
import os
import tempfile

import bpy
import build_scene

WIDTH, HEIGHT = 720, 360  # half a degree per pixel


def panorama(sun_elevation):
    """Linear pixels of the whole sky, rows from the bottom up, sun in the middle column."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    spec = {"type": "sky", "sun_elevation_deg": sun_elevation, "sun_azimuth_deg": 0, "strength": 1}
    build_scene.add_world(spec, {}, {})
    data = bpy.data.cameras.new("camera")
    data.type = "PANO"
    data.panorama_type = "EQUIRECTANGULAR"
    camera = build_scene.link(bpy.data.objects.new("camera", data))
    camera.rotation_euler = (math.pi / 2, 0, 0)  # towards azimuth 0
    scene = bpy.context.scene
    scene.camera = camera
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = WIDTH, HEIGHT
    render.image_settings.file_format = "OPEN_EXR"
    render.image_settings.color_depth = "32"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    with tempfile.TemporaryDirectory() as folder:
        render.filepath = os.path.join(folder, "sky.exr")
        bpy.ops.render.render(write_still=True)
        image = build_scene.load_image(render.filepath, data=True)
        pixels = list(image.pixels)
    return pixels


def sample(pixels, elevation, azimuth):
    x = min(WIDTH - 1, int((azimuth / 360 + 0.5) * WIDTH))
    y = min(HEIGHT - 1, int((elevation / 180 + 0.5) * HEIGHT))
    start = 4 * (y * WIDTH + x)
    return [float(f"{c:.3g}") for c in pixels[start : start + 3]]


def build(params):
    grid = {name: params[name] for name in ("sun_elevations", "elevations", "azimuths")}
    rgb = []
    for sun in grid["sun_elevations"]:
        pixels = panorama(sun)
        for elevation in grid["elevations"]:
            for azimuth in grid["azimuths"]:
                rgb += sample(pixels, elevation, azimuth)
    with open(params["out"], "w", encoding="utf-8") as fh:
        json.dump({**grid, "rgb": rgb}, fh, separators=(",", ":"))
        fh.write("\n")
