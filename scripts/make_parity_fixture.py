#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Write ``tests/fixtures/viewer-parity.json``: what Python makes of a set of scenes.

The editor has its own scene reader and keyframe maths in TypeScript. Its tests compare them with
this file, and ``tests/test_viewer_parity.py`` checks that the file is up to date. Run this again
after changing the schema, ``scene_file.py`` or ``rf_math.py``.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from reelforge.blender_scripts import rf_math as rm
from reelforge.scene_file import frame_count, normalise, resolve_uri, validate

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "viewer-parity.json"

MINIMAL = {
    "format": "reelforge-scene",
    "version": 0,
    "clip": {"duration_s": 2},
    "camera": {"path": [{"t": 0, "position": [4, 1.6, 5], "look_at": [0, 0.5, 0]}]},
}
LICENCE = {"name": "CC0-1.0", "source": "test"}
HDRI = {"id": "h", "type": "hdri", "uri": "a.hdr", "licence": LICENCE, "fallback": {"type": "sky"}}
CRATE = {
    "id": "crate", "type": "model", "uri": "c.glb", "licence": LICENCE,
    "fallback": {"type": "primitive", "shape": "cube"},
}  # fmt: skip


def scene(**parts):
    """The minimal scene with some top-level parts replaced."""
    return {**copy.deepcopy(MINIMAL), **parts}


def camera(*path, **settings):
    return scene(camera={**settings, "path": list(path)})


def light(**spec):
    return scene(lights=[spec])


def key(t, **values):
    return {"t": t, "position": [0, 1, 5], **values}


AT = {"look_at": [0, 0, 0]}
BOX = {"id": "box", "type": "primitive", "shape": "cube"}
SPIN = [{"t": 0, "rotation_deg": [0, 0, 0]}]

VALID = {
    "minimal": scene(),
    "every default": scene(
        assets=[HDRI, CRATE],
        world={"type": "hdri", "asset": "h"},
        lights=[
            {"id": "s", "type": "sun"},
            {"id": "p", "type": "point", "position": [0, 1, 0], "power_w": 1},
            {"id": "c", "type": "spot", "position": [0, 1, 0], "power_w": 1, **AT},
            {"id": "a", "type": "area", "position": [0, 1, 0], "power_w": 1, **AT},
        ],
        objects=[BOX, {"id": "m", "type": "model", "asset": "crate"}],
        motion=[{"object": "box", "keyframes": SPIN}],
        post={"grain": 0.5},
    ),
    "zoom, roll and focus": camera(
        key(0, **AT, lens_mm=24, interpolation="linear"),
        key(0.5, look_at=[1, 0, 0], roll_deg=30),
        key(1.25, look_at=[1, 2, 0], focus_distance_m=3, interpolation="hold"),
        key(1.5, position=[3, 2, 1], look_at=[1, 2, 0], lens_mm=85),
        f_stop=2.8,
    ),
    "turns": camera(
        key(0.25, rotation_deg=[0, 0, 0]),
        key(1.75, position=[2, 0, -3], rotation_deg=[-20, 370, 15]),
        focus_distance_m=4,
    ),
    "straight down": camera(key(0, position=[1, 9, 2], look_at=[1, 0, 2], roll_deg=10)),
    "warnings": scene(
        assets=[HDRI],
        world={"type": "color", "color": "#000000", "strength": 0},
        motion=[],
        camera={"path": [key(0, **AT), key(5, **AT)]},
    ),
}

INVALID = {
    "not an object": [1],
    "wrong format": scene(format="other"),
    "wrong version": scene(version=1),
    "unknown key": scene(colour=1),
    "missing camera": {k: v for k, v in MINIMAL.items() if k != "camera"},
    "odd width": scene(clip={"width": 101, "duration_s": 1}),
    "zero duration": scene(clip={"duration_s": 0}),
    "text for a number": scene(clip={"duration_s": "2"}),
    "true for a number": scene(seed=True),
    "no keyframes": camera(),
    "two coordinates": camera(key(0, **AT) | {"position": [0, 1]}),
    "bad colour": scene(world={"type": "color", "color": "#12345"}),
    "colour with newline": scene(world={"type": "color", "color": "#123456\n"}),
    "bad id": scene(objects=[{**BOX, "id": "-box"}]),
    "unknown world": scene(world={"type": "stars"}),
    "world without type": scene(world={}),
    "light without power": light(id="p", type="point", position=[0, 0, 0]),
    "light with another's field": light(id="s", type="sun", power_w=3),
    "bad fallback": scene(assets=[{**HDRI, "fallback": {"type": "primitive", "shape": "cube"}}]),
    "no licence": scene(assets=[{k: v for k, v in HDRI.items() if k != "licence"}]),
    "duplicate ids": scene(objects=[BOX, BOX]),
    "no such asset": scene(world={"type": "hdri", "asset": "nope"}),
    "wrong kind of asset": scene(assets=[CRATE], world={"type": "hdri", "asset": "crate"}),
    "no such texture": scene(objects=[{**BOX, "material": {"normal_texture": "nope"}}]),
    "times go back": camera(key(1, **AT), key(1, **AT)),
    "looks nowhere": camera(key(0)),
    "looks at itself": camera(key(0, look_at=[0, 1, 5])),
    "both aims": camera(key(0, **AT, rotation_deg=[0, 0, 0])),
    "mixed aims": camera(key(0, **AT), key(1, rotation_deg=[0, 0, 0])),
    "roll without look_at": camera(key(0, rotation_deg=[0, 0, 0], roll_deg=5)),
    "no focus": camera(key(0, rotation_deg=[0, 0, 0]), f_stop=2),
    "clip planes": camera(key(0, **AT), clip_near_m=2000),
    "two light colours": light(id="s", type="sun", color="#ffffff", temperature_k=5000),
    "light aims at itself": light(
        id="a", type="area", position=[1, 1, 1], look_at=[1, 1, 1], power_w=1
    ),
    "motion without target": scene(motion=[{"keyframes": SPIN}]),
    "motion of nothing": scene(motion=[{"object": "nope", "keyframes": SPIN}]),
    "node without gltf": scene(motion=[{"node": "n", "keyframes": SPIN}]),
    "moved twice": scene(objects=[BOX], motion=[{"object": "box", "keyframes": SPIN}] * 2),
    "empty keyframe": scene(objects=[BOX], motion=[{"object": "box", "keyframes": [{"t": 0}]}]),
}

MOTION = [
    {"t": 0, "position": [0, 0, 0]},
    {"t": 0.5, "rotation_deg": [0, 90, 0], "interpolation": "ease"},
    {"t": 1, "position": [2, 4, -6], "interpolation": "hold"},
    {"t": 1.5, "position": [1, 1, 1], "rotation_deg": [30, -90, 720], "scale": [1, 2, 3]},
]
TIMES = [0, 0.1, 0.5, 0.9999999, 1, 1.2, 1.2499, 1.25, 1.5, 1.7, 2]
URIS = [
    "a.glb", "b/c d.png", "cache:polyhaven/x.hdr", "", "cache:", "/etc/passwd", "../a", "b/../../a",
    "b/..", "a\\b", "C:/a", "http://x/y", "cache:/etc", "cache:../a", "cache:cache:a", "a\0b",
]  # fmt: skip


def _issue_places(data):
    return sorted({f"{i.severity} {i.path}" for i in validate(data)})


def _camera_samples(full):
    for t in TIMES:
        state = rm.camera_state(full["camera"], t)
        yield {"t": t, **state}


def _uri_ok(uri):
    try:
        resolve_uri(uri, Path("/scenes"), Path("/cache"))
    except ValueError:
        return False
    return True


def build():
    """The fixture as plain JSON data."""
    valid = []
    for name, data in VALID.items():
        full = normalise(data)
        valid.append(
            {
                "name": name,
                "scene": data,
                "issues": _issue_places(data),
                "normalised": full,
                "frames": frame_count(full),
                "camera": list(_camera_samples(full)),
            }
        )
    motion = [{"interpolation": "linear", **k} for k in MOTION]
    channels = rm.channel_keyframes(motion, ("position", "rotation_deg", "scale"))
    out = {
        "valid": valid,
        "invalid": [
            {"name": name, "scene": data, "issues": _issue_places(data)}
            for name, data in INVALID.items()
        ],
        "motion": {
            "keyframes": motion,
            "samples": [{"t": t, **rm.sample_channels(channels, t)} for t in TIMES],
        },
        "euler": [
            {"rotation_deg": r, "matrix": rm.euler_matrix(r)}
            for r in ([10, 20, 30], [-95, 40, 170])
        ],
        "sun": [
            {"elevation_deg": e, "azimuth_deg": a, "direction": rm.direction_to_sun(e, a)}
            for e, a in ((0, 0), (0, 90), (28, 120), (-10, 250))
        ],
        "kelvin": [
            {"k": k, "rgb": rm.kelvin_to_linear(k)} for k in (1000, 2700, 5200, 6500, 20000)
        ],
        "uris": [{"uri": u, "ok": _uri_ok(u)} for u in URIS],
    }
    return json.loads(json.dumps(out))


def main() -> int:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
