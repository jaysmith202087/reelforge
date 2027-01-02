# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""The viewer and the render must frame a scene alike: same camera, geometry and motion."""

import copy
import json
import math
import os
import shutil

import cv2
import numpy as np
import pytest

import scripts.check_parity as cp
from reelforge.paths import REPO_ROOT
from reelforge.scene_file import load_scene, validate
from tests.gltf_files import triangle_doc, write_gltf

EXAMPLES = REPO_ROOT / "examples" / "scenes"
CC0 = {"name": "CC0-1.0", "source": "test"}


# --- measuring, with drawn pictures ------------------------------------------------------


def drawing(move=None, skip=None, size=(480, 270), zoom=1.0, turn=0.0, shift=(0.0, 0.0)):
    """Blocks in several colours; the picture can be changed, or one block moved or left out."""
    (w, h), fine = size, 16
    image = np.full((h * 2, w * 2, 3), 200, np.uint8)
    for n in range(15):
        if n == skip:
            continue
        x, y = 90 + 180 * (n % 5), 80 + 180 * (n // 5)
        dx, dy = move[1] if move and move[0] == n else (0, 0)
        corners = cv2.boxPoints(((x + 2 * dx, y + 2 * dy), (70, 50), 25.0 * n))
        color = [(40, 30, 150), (60, 120, 20), (140, 60, 20)][n % 3]
        points = np.round(corners * fine).astype(int)
        cv2.fillConvexPoly(image, points, color, cv2.LINE_AA, shift=4)
    matrix = cv2.getRotationMatrix2D((w - 0.5, h - 0.5), -turn, zoom)
    matrix[:, 2] += 2 * np.array(shift)
    border = {"flags": cv2.INTER_CUBIC, "borderMode": cv2.BORDER_REPLICATE}
    image = cv2.warpAffine(image, matrix, (2 * w, 2 * h), **border)
    return cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)


def test_equal_pictures_have_the_same_framing():
    framing = cp.compare(drawing(), drawing())
    assert framing.framing_error < 0.01
    assert framing.worst_part < 0.01
    assert framing.found == 1
    assert framing.problem() is None


@pytest.mark.parametrize(
    ("shift", "zoom", "turn"),
    [((0.5, 0), 1, 0), ((0, -0.5), 1, 0), ((0, 0), 1.005, 0), ((0, 0), 1, 0.3), ((2, 1), 0.99, -1)],
)
def test_measures_shift_zoom_and_turn(shift, zoom, turn):
    framing = cp.compare(drawing(), drawing(shift=shift, zoom=zoom, turn=turn))
    assert framing.shift == pytest.approx(shift, abs=0.05)
    assert framing.zoom == pytest.approx(zoom, abs=0.0005)
    assert framing.turn_deg == pytest.approx(turn, abs=0.02)
    spin = zoom * np.exp(1j * math.radians(turn))
    corners = np.array([240 + 135j, 240 - 135j, -240 + 135j, -240 - 135j])
    offsets = abs(spin * corners + complex(*shift) - corners)
    assert framing.framing_error == pytest.approx(offsets.max(), abs=0.15)
    assert "framing" in framing.problem()


def test_one_wrong_block_is_found_although_the_framing_fits():
    moved = cp.compare(drawing(), drawing(move=(7, (1.5, 0))))
    assert moved.percent(moved.framing_error) < cp.TOLERANCE
    assert "a part of the picture is" in moved.problem()
    for pair in ((drawing(), drawing(skip=7)), (drawing(skip=7), drawing())):
        assert "missing" in cp.compare(*pair).problem()


def test_pictures_that_cannot_be_compared():
    blank = np.full((270, 480, 3), 90, np.uint8)
    with pytest.raises(cp.ParityError, match="too few sharp edges"):
        cp.compare(blank, drawing())
    with pytest.raises(cp.ParityError, match="do not match"):
        cp.compare(drawing(), blank)
    with pytest.raises(cp.ParityError, match="different sizes"):
        cp.compare(drawing(), drawing(size=(470, 270)))
    horizon = blank.copy()
    horizon[100:] = 20  # shows no sideways movement
    with pytest.raises(cp.ParityError, match="too alike"):
        cp.compare(horizon, horizon)


@pytest.mark.parametrize(
    ("clip", "size"),
    [((1920, 1080), (480, 270)), ((1080, 1920), (270, 480)), ((100, 62), (100, 62)),
     ((1000, 1000), (480, 480)), ((1998, 1080), (444, 240))],
)  # fmt: skip
def test_picture_size_keeps_the_exact_shape(clip, size):
    assert cp.picture_size(*clip, 480) == size
    assert clip[0] * size[1] == clip[1] * size[0]


# --- the real thing ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def viewer(tmp_path_factory):
    problem = cp.viewer_problem()
    if problem:
        if "viewer" in os.environ.get("REELFORGE_REQUIRE_RENDER", "").split(","):
            pytest.fail(f"REELFORGE_REQUIRE_RENDER asks for the viewer, but: {problem}")
        pytest.skip(problem)
    with cp.ViewerPage(tmp_path_factory.mktemp("scenes")) as page:
        yield page


def camera(*keys, **settings):
    return {**settings, "path": [{"t": t, **key} for t, key in keys]}


def scene(width, height, camera, **parts):
    """A wall of different shapes, some of them moving, seen by ``camera``."""
    objects = []
    for n in range(20):
        col, row = n % 5, n // 5
        shape = ["sphere", "cube", "cone", "cylinder", "plane"][(n + row) % 5]
        objects.append(
            {
                "id": f"o{n}", "type": "primitive", "shape": shape, "size": [0.5, 0.6, 0.4],
                "position": [(col - 2) * 1.1, (row - 1) * 1.1, 0.7 * ((n * 7) % 3 - 1)],
                "rotation_deg": [60 + 20 * n, 30 * n, 10], "scale": [1, 1 + 0.1 * col, 1],
            }
        )  # fmt: skip
    return {
        "format": "reelforge-scene", "version": 0,
        "clip": {"width": width, "height": height, "fps": 24, "duration_s": 1},
        "camera": camera, "objects": objects, **parts,
    }  # fmt: skip


AHEAD = {"position": [0, 0.5, 8], "look_at": [0, 0.5, 0]}
SIDE = {"position": [2.5, 1.5, 6], "look_at": [0, 0.5, 0]}


def red_triangle(folder):
    """A glTF with a turned parent and a child that the scene file moves."""
    nodes = [
        {"name": "base", "children": [1], "translation": [-1, -1, 1], "rotation": [0, 0.6, 0, 0.8]},
        {"name": "flag", "mesh": 0},
    ]
    red = {"pbrMetallicRoughness": {"baseColorFactor": [0.6, 0, 0, 1]}, "doubleSided": True}
    doc, _ = triangle_doc(nodes, materials=[red], scenes=[{"nodes": [0]}])
    doc["meshes"][0]["primitives"][0]["material"] = 0
    write_gltf(folder / "flag.gltf", doc)


CRATE = {
    "id": "crate", "type": "model", "uri": "cache:no/such.glb", "licence": CC0,
    "fallback": {"type": "primitive", "shape": "cube", "size": [0.5, 1, 0.5], "color": "#b0a000"},
}  # fmt: skip
CASES = {
    # A dolly with zoom and roll, seen half way.
    "wide": (12, scene(480, 270, camera((0, AHEAD | {"lens_mm": 35}),
                                        (1, SIDE | {"lens_mm": 50, "roll_deg": 20})))),
    "tall": (0, scene(270, 480, camera((0, SIDE | {"roll_deg": -15}), lens_mm=40))),
    "vertical sensor": (0, scene(480, 270, camera(
        (0, {"position": [-3, 0, 7], "rotation_deg": [5, -20, -8]}),
        sensor_fit="vertical", sensor_mm=24, lens_mm=35))),
    "horizontal sensor": (0, scene(240, 320, camera(
        (0, AHEAD), sensor_fit="horizontal", sensor_mm=23.5, lens_mm=28))),
    "moving things": (17, scene(
        480, 270, camera((0, SIDE), (1, SIDE | {"position": [2, 1, 6]}), lens_mm=35),
        gltf={"uri": "flag.gltf"}, assets=[CRATE],
        objects=[
            {"id": "ground", "type": "primitive", "shape": "plane", "size": [6, 1, 6],
             "position": [0, -1, 0]},
            {"id": "ball", "type": "primitive", "shape": "sphere", "position": [1, 0, 0]},
            {"id": "box", "type": "model", "asset": "crate", "position": [0, -1, 1.5]},
        ],
        motion=[
            {"node": "flag", "keyframes": [{"t": 0, "rotation_deg": [0, 0, 0]},
                                           {"t": 1, "rotation_deg": [20, 120, 40]}]},
            {"object": "ball", "keyframes": [
                {"t": 0, "position": [1, 0, 0], "scale": [1, 1, 1], "interpolation": "ease"},
                {"t": 1, "position": [-1, 1, -1], "scale": [1.5, 0.5, 1]}]},
            {"object": "box", "keyframes": [{"t": 0, "rotation_deg": [0, 0, 0]},
                                            {"t": 1, "rotation_deg": [0, 200, 0]}]},
        ])),
}  # fmt: skip


@pytest.fixture
def pictures(blender, viewer):
    def draw(data, frame):
        path = viewer.scenes / "test.scene.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        red_triangle(viewer.scenes)
        full = cp.plain(load_scene(path))
        size = (data["clip"]["width"], data["clip"]["height"])
        render = cp.render_picture(full, viewer.scenes, frame, size, blender=blender)

        def show(frame=frame, change=lambda scene: None):
            shown = copy.deepcopy(full)
            change(shown)
            return viewer.shot(path.name, frame, size, shown)

        return render, show

    return draw


@pytest.mark.parametrize("name", CASES)
def test_viewer_frames_like_the_render(pictures, name):
    frame, data = CASES[name]
    render, show = pictures(data, frame)
    framing = cp.compare(render, show())
    assert framing.problem() is None, str(framing)
    assert framing.found > 0.9, str(framing)


def test_small_differences_are_caught(pictures):
    """Otherwise the test above would prove nothing."""
    frame, data = CASES["moving things"]
    render, show = pictures(data, frame)

    def wrong(**changes):
        return cp.compare(render, show(**changes)).problem()

    assert "framing" in wrong(change=lambda s: s["camera"].update(lens_mm=35.2))
    assert wrong(frame=frame + 1)
    assert "part" in wrong(change=lambda s: s["motion"].pop(0))
    assert "part" in wrong(change=lambda s: s["objects"].pop(1) and s["motion"].pop(1))


def test_command_checks_an_example(blender, viewer, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cp, "find_blender", lambda: blender)
    scene = str(EXAMPLES / "courtyard.scene.json")
    # Two Playwright sessions cannot run at once, so the command gets the open page.
    monkeypatch.setattr(cp, "viewer_problem", lambda: None)
    monkeypatch.setattr(cp, "ViewerPage", lambda scenes: Borrowed(viewer, scenes))
    assert cp.main([scene, "--frames", "24", "--out", str(tmp_path)]) == 0
    assert "frame 24: same framing" in capsys.readouterr().out
    assert cv2.imread(str(tmp_path / "courtyard-0024.png")).shape == (270, 3 * 480, 3)
    # Too strict a tolerance fails, and a scene without anything to see is not called the same.
    assert cp.main([scene, "--frames", "0", "--out", str(tmp_path), "--tolerance", "0.0001"]) == 1
    minimal = str(EXAMPLES / "minimal.scene.json")
    assert cp.main([minimal, "--frames", "0", "--out", str(tmp_path)]) == 1
    assert "too few sharp edges" in capsys.readouterr().out


class Borrowed:
    """The page of the ``viewer`` fixture, with other scene files."""

    def __init__(self, page, scenes):
        shutil.copytree(scenes, page.scenes, dirs_exist_ok=True)
        self.page = page

    def __enter__(self):
        return self.page

    def __exit__(self, *exc):
        pass


def test_viewer_refuses_a_bad_scene(viewer):
    (viewer.scenes / "bad.scene.json").write_text('{"format": "other"}')
    with pytest.raises(cp.ParityError, match="refuses bad.scene.json"):
        viewer.shot("bad.scene.json", 0, (160, 90))


def test_plain_scenes_are_valid_and_leave_the_original_alone():
    original = load_scene(EXAMPLES / "courtyard.scene.json")
    before = copy.deepcopy(original)
    plain = cp.plain(original)
    assert original == before
    assert not [i for i in validate(plain) if i.severity == "error"]
    assert plain["camera"]["path"] == original["camera"]["path"]
    assert plain["motion"] == original["motion"]


def test_bad_requests_are_reported(capsys, tmp_path):
    assert cp.main([str(tmp_path / "none.scene.json")]) == 1
    assert cp.main([str(EXAMPLES / "minimal.scene.json"), "--frames", "9999"]) == 1
    assert capsys.readouterr().err.count("parity check failed") == 2
