# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Moving scenes in Blender: every frame shows what the scene format says for its time."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

import reelforge.scene_render as sr
from reelforge.blender import SCRIPTS_DIR, BlenderError, FrameSettings, render_frame
from reelforge.blender_scripts import rf_math as rm
from reelforge.cli import main
from reelforge.scene_file import load_scene_issues
from reelforge.scene_render import build_params, render_clip, render_still
from reelforge.tools import find_tool
from reelforge.video import VideoError
from tests.gltf_files import TRIANGLE, triangle_doc, write_gltf
from tests.test_build_scene import (
    FROM_BLENDER,
    expected_view,
    in_scene_axes,
    same_points,
    scene_dict,
    write_scene,
)

needs_ffmpeg = pytest.mark.skipif(not find_tool("ffmpeg").found, reason="no ffmpeg")
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "scenes"
CORNERS = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) / 2

# Runs inside Blender: builds the scene, then steps through frames and writes what it finds.
PROBE = """
import json, sys
sys.path.insert(0, {scripts!r})
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from build_scene import build as build_scene

def build(params):
    build_scene(params)
    scene, out = bpy.context.scene, {{}}
    scene.render.resolution_x, scene.render.resolution_y = params["size"]
    out["fps"] = scene.render.fps / scene.render.fps_base
    out["animated"] = sorted(o.name for o in bpy.data.objects if o.animation_data)
    out["frames"] = []
    for frame in params["probe_frames"]:
        whole = int(frame // 1)
        scene.frame_set(whole, subframe=frame - whole)
        cam = scene.camera
        out["frames"].append(dict(
            points=[list(world_to_camera_view(scene, cam, Vector(p))) for p in params["points"]],
            eye=list(cam.matrix_world.translation),
            lens=cam.data.lens, focus=cam.data.dof.focus_distance,
            verts={{i.object.name: [list(i.matrix_world @ v.co) for v in i.object.data.vertices]
                   for i in bpy.context.evaluated_depsgraph_get().object_instances
                   if i.object.type == "MESH"}}))
    json.dump(out, open(params["out"], "w"))
"""


@pytest.fixture
def play(blender, tmp_path):
    def run(scene, frames, points=(), probe_frames=None):
        path = write_scene(tmp_path, scene)
        full, _ = load_scene_issues(path)
        params = build_params(full, tmp_path, tmp_path, frames=frames)
        params |= {
            "out": str(tmp_path / "probe.json"),
            "size": [full["clip"]["width"], full["clip"]["height"]],
            "points": [rm.to_blender(p) for p in points],
            "probe_frames": list(probe_frames or frames),
        }
        script = tmp_path / "probe_script.py"
        script.write_text(PROBE.format(scripts=str(SCRIPTS_DIR)))
        settings = FrameSettings(width=8, height=8, samples=1)
        render_frame(script, tmp_path / "p.png", settings, params, blender=blender, timeout=120)
        return json.loads((tmp_path / "probe.json").read_text())

    return run


def clip(fps, duration):
    return {"duration_s": duration, "fps": fps, "width": 160, "height": 90}


def test_camera_dolly_zoom_and_focus_pull(play):
    path = [
        {"t": 0, "position": [0, 1, 8], "look_at": [0, 1, 0], "focus_distance_m": 8,
         "interpolation": "linear"},
        {"t": 1, "position": [4, 2, 4], "look_at": [0, 0, 0], "lens_mm": 85,
         "focus_distance_m": 2},
    ]  # fmt: skip
    scene = scene_dict(clip=clip(8, 1.5), camera={"lens_mm": 35, "f_stop": 2, "path": path})
    points = [(0, 0, 0), (1, 2, -3), (-1, 0.5, 1)]
    out = play(scene, range(12), points)
    assert out["fps"] == 8
    for n, frame in enumerate(out["frames"]):
        u = min(1, n / 8)
        eye, target = [4 * u, 1 + u, 8 - 4 * u], [0, 1 - u, 0]
        assert frame["lens"] == pytest.approx(35 + 50 * u, abs=1e-4)
        assert frame["focus"] == pytest.approx(8 - 6 * u, abs=1e-5)
        rotation = rm.look_at_matrix(eye, target)
        for point, got in zip(points, frame["points"], strict=True):
            want = expected_view(point, eye, rotation, 35 + 50 * u, 36, "auto", (160, 90))
            assert got == pytest.approx(want, abs=1e-4)


def test_objects_turn_ease_and_jump(play):
    objects = [
        {"id": name, "type": "primitive", "shape": "cube", "size": [1, 2, 3]}
        for name in ("spin", "slide", "still")
    ]
    motion = [
        {"object": "spin", "keyframes": [
            {"t": 0, "rotation_deg": [0, 0, 0]}, {"t": 2, "rotation_deg": [90, 720, 0]}]},
        {"object": "slide", "keyframes": [
            {"t": 0, "position": [0, 0, 0], "interpolation": "ease"},
            {"t": 1, "position": [4, 0, 0], "scale": [1, 1, 1], "interpolation": "hold"},
            {"t": 2, "position": [0, 5, 0], "scale": [2, 3, 1]}]},
        {"object": "still", "keyframes": [
            {"t": 0, "position": [7, 0, 0]}, {"t": 2, "position": [7, 0, 0]}]},
    ]  # fmt: skip
    out = play(scene_dict(clip=clip(10, 2.2), objects=objects, motion=motion), range(22))
    assert out["animated"] == ["slide", "spin"]  # nothing is written for things that stay put
    box = CORNERS * (1, 2, 3)
    for n, frame in enumerate(out["frames"]):
        t = n / 10
        got = {name: in_scene_axes(v) for name, v in frame["verts"].items()}
        u = min(1, t / 2)
        turned = box @ np.array(rm.euler_matrix((90 * u, 720 * u, 0))).T
        assert same_points(got["spin"], turned)
        if n < 20:
            v = min(1, t)
            slid = box + (4 * (3 * v**2 - 2 * v**3), 0, 0)
        else:
            slid = box * (2, 3, 1) + (0, 5, 0)
        assert same_points(got["slide"], slid)
        assert same_points(got["still"], box + (7, 0, 0))


def test_gltf_node_moves_inside_its_parent(play, tmp_path):
    doc, _ = triangle_doc(
        [
            {"name": "body", "translation": [1, 2, 3], "scale": [2, 2, 2], "children": [1]},
            {"name": "wheel", "mesh": 0, "translation": [0, 0, 1]},
        ],
        scenes=[{"nodes": [0]}],
    )
    write_gltf(tmp_path / "s.gltf", doc)
    motion = [
        {"node": "body", "keyframes": [
            {"t": 0, "position": [1, 2, 3]}, {"t": 1, "position": [5, 2, 3]}]},
        {"node": "wheel", "keyframes": [
            {"t": 0, "rotation_deg": [0, 0, 0]}, {"t": 1, "rotation_deg": [0, 0, -180]}]},
    ]  # fmt: skip
    out = play(scene_dict(clip=clip(4, 1), gltf={"uri": "s.gltf"}, motion=motion), range(4))
    for n, frame in enumerate(out["frames"]):
        turned = np.array(TRIANGLE) @ np.array(rm.euler_matrix((0, 0, -45 * n))).T + (0, 0, 1)
        (verts,) = frame["verts"].values()
        assert same_points(in_scene_axes(verts), turned * 2 + (1 + n, 2, 3))


def test_part_of_a_clip_and_the_moments_around_it(play):
    """Motion goes on half a frame outside the range, which motion blur will need."""
    path = [
        {"t": 0, "position": [0, 0, 5], "look_at": [0, 0, 0], "interpolation": "linear"},
        {"t": 2, "position": [10, 0, 5], "look_at": [10, 0, 0]},
    ]
    scene = scene_dict(clip=clip(23.976, 2), camera={"path": path})
    probe_frames = [9.5, 10, 11.5, 12, 12.5]
    out = play(scene, range(10, 13), probe_frames=probe_frames)
    assert out["fps"] == pytest.approx(23.976, abs=1e-4)
    for n, frame in zip(probe_frames, out["frames"], strict=True):
        eye = FROM_BLENDER @ frame["eye"]
        assert eye == pytest.approx((5 * n / 23.976, 0, 5), abs=1e-4)


# --- rendered clips ----------------------------------------------------------------------


def moving_ball():
    ball = {"id": "ball", "type": "primitive", "shape": "sphere", "position": [-1.5, 1, 0]}
    ball["material"] = {"color": "#ff2000", "roughness": 1}
    keys = [{"t": 0, "position": [-1.5, 1, 0]}, {"t": 0.5, "position": [1.5, 1, 0]}]
    return scene_dict(
        clip={"duration_s": 0.5, "fps": 8, "width": 160, "height": 90},
        world={"type": "color", "color": "#8080ff"},
        objects=[ball, {"id": "floor", "type": "primitive", "shape": "plane", "size": [9, 1, 9]}],
        motion=[{"object": "ball", "keyframes": keys}],
        seed=3,
    )


def ball_x(image):
    """Horizontal centre of the red pixels, in scene metres on the plane of the ball."""
    image = image.astype(int)
    columns = np.nonzero(image[..., 2] > image[..., 0] + 40)[1]
    return (columns.mean() + 0.5 - 80) / (35 / 36 * 160 / 5)


@needs_ffmpeg
def test_clip_shows_the_motion_and_matches_stills(blender, tmp_path):
    path, frames_dir, seen = write_scene(tmp_path, moving_ball()), tmp_path / "frames", []
    result = render_clip(
        path, tmp_path / "clip.mp4", samples=4, frames_dir=frames_dir, blender=blender,
        timeout=240, on_frame=lambda n, s: seen.append(n),
    )  # fmt: skip
    assert seen == [0, 1, 2, 3] and result.fps == 8
    assert [p.name for p in sorted(frames_dir.iterdir())] == [f"frame_{n:06d}.png" for n in seen]
    video = cv2.VideoCapture(str(result.path))
    for n in seen:
        png = cv2.imread(str(frames_dir / f"frame_{n:06d}.png"))
        ok, shown = video.read()
        assert ok
        for image in (png, shown):
            assert ball_x(image) == pytest.approx(-1.5 + 0.75 * n, abs=0.06)
    assert not video.read()[0]

    # A single frame is the same picture, noise included, so frames can be redone one by one.
    render_still(path, tmp_path / "s.png", frame=2, samples=4, blender=blender, timeout=120)
    assert (cv2.imread(str(tmp_path / "s.png")) == cv2.imread(str(result.sequence.paths[2]))).all()


def test_noise_changes_from_frame_to_frame(blender, tmp_path):
    scene = moving_ball()
    del scene["motion"]
    path = write_scene(tmp_path, scene)
    shots = []
    for n in (0, 1):
        render_still(path, tmp_path / "s.png", frame=n, samples=2, blender=blender, timeout=120)
        shots.append(cv2.imread(str(tmp_path / "s.png")).astype(int))
    assert (shots[0] != shots[1]).any()
    assert abs(shots[0].mean() - shots[1].mean()) < 1


def test_camera_through_target_stops_before_rendering(blender, tmp_path):
    path = [
        {"t": 0, "position": [0, 0, 1], "look_at": [0, 0, 0], "interpolation": "linear"},
        {"t": 1, "position": [0, 0, -1], "look_at": [0, 0, 0]},
    ]
    scene = write_scene(tmp_path, scene_dict(clip=clip(4, 1), camera={"path": path}))
    seen = []
    with pytest.raises(BlenderError, match="reaches its look_at point"):
        render_clip(scene, tmp_path / "c.mp4", blender=blender, timeout=120,
                    on_frame=lambda n, s: seen.append(n))  # fmt: skip
    assert seen == [] and not (tmp_path / "c.mp4").exists()


# --- without Blender ---------------------------------------------------------------------


def fake_sequence(calls):
    def fake(script, folder, frames, settings, params, **kwargs):
        calls.update(frames=frames, settings=settings, params=params, folder=Path(folder))
        for n in frames:
            image = np.zeros((settings.height, settings.width, 3), np.uint8)
            cv2.imwrite(str(Path(folder) / f"frame_{n:06d}.png"), image)
            kwargs["on_frame"](n, 0.5)
        seconds = [0.5] * len(frames)
        return sr.SequenceResult(
            Path(folder), frames, settings.width, settings.height, "5.3", seconds
        )

    return fake


@needs_ffmpeg
def test_cli_render(tmp_path, monkeypatch, capsys):
    calls = {}
    monkeypatch.setattr(sr, "render_frames", fake_sequence(calls))
    monkeypatch.setenv("REELFORGE_RENDERS", str(tmp_path))
    scene = str(EXAMPLES / "courtyard.scene.json")
    assert main(["render", scene, "--scale", "0.33", "--frames", "10-12", "--json"]) == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["path"] == str(tmp_path / "courtyard.mp4")
    assert (report["first_frame"], report["frames"], report["fps"]) == (10, 3, 24)
    assert (report["width"], report["height"]) == (316, 178)  # even, though 0.33 x 540 is not
    assert "frame 11: 0.5 s" in captured.err
    assert calls["params"]["frames"] == [10, 12] and calls["settings"].seed == 7
    assert not calls["folder"].exists()  # temporary frames are cleaned up
    assert main(["render", scene, "--scale", "0.1"]) == 0
    assert calls["frames"] == range(48) and "48 frames at 24 fps" in capsys.readouterr().out


def test_bad_requests_fail_before_blender_starts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sr, "render_frames", lambda *a, **k: pytest.fail("started Blender"))
    path = write_scene(tmp_path, scene_dict())
    with pytest.raises(ValueError, match="inside 0 to 23"):
        render_clip(path, tmp_path / "c.mp4", frames=range(20, 25))
    with pytest.raises(ValueError, match="from 0 to 23"):
        render_still(path, tmp_path / "s.png", frame=24)
    with pytest.raises(ValueError, match=r"\.mp4"):
        render_clip(path, tmp_path / "c.avi")
    monkeypatch.setenv("REELFORGE_FFMPEG", "/no/ffmpeg")
    with pytest.raises(VideoError, match="/no/ffmpeg"):
        render_clip(path, tmp_path / "c.mp4")
    assert main(["render", str(path), "--out", str(tmp_path / "c.mp4")]) == 1
    assert "/no/ffmpeg" in capsys.readouterr().err
    for bad in ("5-2", "x", "-3"):
        with pytest.raises(SystemExit):
            main(["render", str(path), f"--frames={bad}"])
