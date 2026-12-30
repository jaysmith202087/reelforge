# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Scene file -> Blender: what gets built, and what the picture shows."""

import json
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

import reelforge.scene_render as sr
from reelforge.blender import SCRIPTS_DIR, BlenderError, FrameSettings, render_frame
from reelforge.blender_scripts import rf_math as rm
from reelforge.cli import main
from reelforge.scene_file import SceneFileError, load_scene_issues
from reelforge.scene_render import build_params, render_still
from tests.gltf_files import TRIANGLE, triangle_doc, write_glb, write_gltf

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "scenes"
CC0 = {"name": "CC0-1.0", "source": "test"}
FROM_BLENDER = np.array(rm.TO_BLENDER).T

# Runs inside Blender: builds the scene, then writes what it finds to a JSON file.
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
    bpy.context.view_layer.update()
    out["points"] = [list(world_to_camera_view(scene, scene.camera, Vector(p)))
                     for p in params["points"]]
    cam = scene.camera.data
    out["camera"] = dict(lens=cam.lens, near=cam.clip_start, far=cam.clip_end,
                         dof=cam.dof.use_dof, fstop=cam.dof.aperture_fstop,
                         focus=cam.dof.focus_distance)
    out["objects"], out["lights"], out["cameras"] = [], {{}}, 0
    for inst in bpy.context.evaluated_depsgraph_get().object_instances:
        obj, m = inst.object, inst.matrix_world
        out["cameras"] += obj.type == "CAMERA"
        if obj.type == "MESH":
            out["objects"].append(dict(name=obj.name, instance=inst.is_instance,
                                       mesh=obj.data.name,
                                       verts=[list(m @ v.co) for v in obj.data.vertices]))
        if obj.type == "LIGHT":
            d = obj.data
            out["lights"][obj.name] = dict(
                type=d.type, energy=d.energy, color=list(d.color), location=list(m.translation),
                direction=list(m.to_3x3() @ Vector((0, 0, -1))),
                right=list(m.to_3x3() @ Vector((1, 0, 0))), visible=obj.visible_camera,
                props={{k: getattr(d, k) for k in
                       ("angle", "shadow_soft_size", "spot_size", "spot_blend", "size", "size_y")
                       if hasattr(d, k)}})
    json.dump(out, open(params["out"], "w"))
"""


def scene_dict(**parts):
    return {
        "format": "reelforge-scene",
        "version": 0,
        "clip": {"duration_s": 1, "width": 160, "height": 90},
        "camera": {"path": [{"t": 0, "position": [0, 1, 5], "look_at": [0, 1, 0]}]},
        **parts,
    }


def write_scene(folder, scene):
    path = folder / "test.scene.json"
    path.write_text(json.dumps(scene), encoding="utf-8")
    return path


@pytest.fixture
def probe(blender, tmp_path):
    def run(scene, points=()):
        path = write_scene(tmp_path, scene)
        full, _ = load_scene_issues(path)
        params = build_params(full, tmp_path, tmp_path)
        clip = full["clip"]
        params |= {
            "out": str(tmp_path / "probe.json"),
            "size": [clip["width"], clip["height"]],
            "points": [rm.to_blender(p) for p in points],
        }
        script = tmp_path / "probe_script.py"
        script.write_text(PROBE.format(scripts=str(SCRIPTS_DIR)))
        settings = FrameSettings(width=8, height=8, samples=1)
        render_frame(script, tmp_path / "probe.png", settings, params, blender=blender, timeout=120)
        return json.loads((tmp_path / "probe.json").read_text())

    return run


@pytest.fixture
def picture(blender, tmp_path):
    def run(scene, samples=8):
        path = write_scene(tmp_path, scene)
        render_still(path, tmp_path / "o.png", samples=samples, blender=blender, timeout=240)
        return cv2.imread(str(tmp_path / "o.png")).astype(float)[..., ::-1]  # RGB

    return run


def in_scene_axes(vertices):
    return np.array(vertices) @ FROM_BLENDER.T


def same_points(a, b, atol=1e-4):
    distances = np.linalg.norm(np.asarray(a)[:, None] - np.asarray(b)[None], axis=2)
    return distances.min(axis=1).max() < atol and distances.min(axis=0).max() < atol


# --- camera ------------------------------------------------------------------------------


def expected_view(point, eye, rotation, lens, sensor, fit, size):
    """Pinhole projection from docs/scene-format.md, written independently of Blender."""
    x, y, z = np.array(rotation).T @ np.subtract(point, eye)
    width, height = size
    side = {"horizontal": width, "vertical": height, "auto": max(size)}[fit]
    pixels = lens / sensor * side / -z
    return 0.5 + x * pixels / width, 0.5 + y * pixels / height, -z


@pytest.mark.parametrize(
    ("size", "fit", "key"),
    [
        ((160, 90), "auto", {"look_at": [0.5, 0, -1]}),
        ((90, 160), "auto", {"look_at": [0.5, 0, -1], "roll_deg": 20, "lens_mm": 85}),
        ((90, 160), "horizontal", {"look_at": [2, 1.6, 0]}),
        ((160, 90), "vertical", {"rotation_deg": [-10, 25, 5]}),
    ],
)
def test_camera_frames_like_a_pinhole_with_that_lens(probe, size, fit, key):
    eye = [2, 1.6, 6]
    camera = {"lens_mm": 28, "sensor_mm": 24, "sensor_fit": fit, "clip_near_m": 0.2}
    camera |= {"clip_far_m": 500, "path": [{"t": 0, "position": eye, **key}]}
    clip = {"duration_s": 1, "width": size[0], "height": size[1]}
    points = [(0, 0, 0), (1, 2, -3), (-2, 0.5, 1), (3, 1, -10)]
    out = probe(scene_dict(clip=clip, camera=camera), points)
    if "look_at" in key:
        rotation = rm.look_at_matrix(eye, key["look_at"], key.get("roll_deg", 0))
    else:
        rotation = rm.euler_matrix(key["rotation_deg"])
    lens = key.get("lens_mm", 28)
    for point, got in zip(points, out["points"], strict=True):
        want = expected_view(point, eye, rotation, lens, 24, fit, size)
        assert got == pytest.approx(want, abs=1e-4)
    cam = out["camera"]
    assert (cam["near"], cam["far"], cam["dof"]) == (pytest.approx(0.2), 500, False)
    assert out["cameras"] == 1


@pytest.mark.parametrize(
    ("camera", "key", "focus"),
    [({}, {}, 5), ({"focus_distance_m": 3}, {}, 3),
     ({"focus_distance_m": 3}, {"focus_distance_m": 2}, 2)],
)  # fmt: skip
def test_focus(probe, camera, key, focus):
    path = [{"t": 0, "position": [3, 5, 0], "look_at": [0, 1, 0], **key}]
    cam = probe(scene_dict(camera={"f_stop": 1.8, **camera, "path": path}))["camera"]
    assert (
        cam["dof"] and cam["fstop"] == pytest.approx(1.8) and cam["focus"] == pytest.approx(focus)
    )


def test_depth_of_field_blurs_what_is_out_of_focus(picture):
    def edge(f_stop):
        block = {"id": "b", "type": "primitive", "shape": "cube", "position": [0, 1, 2]}
        block["material"] = {"color": "#000000", "roughness": 1}
        camera = {"lens_mm": 50, "f_stop": f_stop, "focus_distance_m": 40}
        camera["path"] = [{"t": 0, "position": [0, 1, 5], "look_at": [0, 1, 0]}]
        world = {"type": "color", "color": "#ffffff"}
        img = picture(scene_dict(world=world, objects=[block], camera=camera), 32)
        row = img[30:60, :, 1].mean(axis=0)  # averaged so noise does not look like an edge
        return np.abs(np.diff(row)).max()

    assert edge(0.7) < 0.5 * edge(None)


# --- lights ------------------------------------------------------------------------------


def test_lights(probe):
    out = probe(
        scene_dict(
            lights=[
                {"id": "sun", "type": "sun", "elevation_deg": 30, "azimuth_deg": 70,
                 "angular_size_deg": 2, "irradiance_w_m2": 4, "color": "#808080"},
                {"id": "bulb", "type": "point", "position": [1, 2, 3], "power_w": 40,
                 "radius_m": 0.1, "temperature_k": 2700},
                {"id": "spot", "type": "spot", "position": [0, 4, 0], "look_at": [0, 0, -4],
                 "power_w": 90, "cone_deg": 50, "softness": 0.3},
                {"id": "panel", "type": "area", "position": [0, 1, 4], "look_at": [0, 1, 0],
                 "power_w": 20, "width_m": 3, "height_m": 0.5},
            ]
        )
    )["lights"]  # fmt: skip

    def scene_vec(name, key):
        return FROM_BLENDER @ out[name][key]

    sun = out["sun"]
    assert (sun["type"], sun["energy"]) == ("SUN", 4)
    assert scene_vec("sun", "direction") == pytest.approx(
        -np.array(rm.direction_to_sun(30, 70)), abs=1e-5
    )
    assert sun["props"]["angle"] == pytest.approx(math.radians(2))
    assert sun["color"] == pytest.approx([0.21586] * 3, abs=1e-4)
    bulb = out["bulb"]
    assert (bulb["type"], bulb["energy"], bulb["visible"]) == ("POINT", 40, False)
    assert scene_vec("bulb", "location") == pytest.approx((1, 2, 3))
    assert bulb["props"]["shadow_soft_size"] == pytest.approx(0.1)
    assert bulb["color"] == pytest.approx(rm.kelvin_to_linear(2700), abs=1e-5)
    spot = out["spot"]
    assert scene_vec("spot", "direction") == pytest.approx(
        (0, -math.sqrt(0.5), -math.sqrt(0.5)), abs=1e-5
    )
    assert spot["props"]["spot_size"] == pytest.approx(math.radians(50))
    assert spot["props"]["spot_blend"] == pytest.approx(0.3)
    panel = out["panel"]
    assert (panel["props"]["size"], panel["props"]["size_y"]) == (3, 0.5)
    assert scene_vec("panel", "right") == pytest.approx((1, 0, 0), abs=1e-5)  # width is level
    assert panel["color"] == [1, 1, 1]


def test_sun_casts_shadows_away_from_its_azimuth_on_the_ground(picture):
    objects = [
        {"id": "ground", "type": "primitive", "shape": "plane", "size": [50, 1, 50]},
        {"id": "post", "type": "primitive", "shape": "cylinder", "size": [0.6, 1, 0.6],
         "position": [0, 0.5, 0]},
    ]  # fmt: skip
    camera = {"path": [{"t": 0, "position": [0, 9, 0], "look_at": [0, 0, 0]}], "lens_mm": 50}
    sun = {"id": "sun", "type": "sun", "elevation_deg": 35, "azimuth_deg": 90}
    img = picture(scene_dict(objects=objects, camera=camera, lights=[sun]))[..., 1]
    # Seen from above with -Z up in the picture, the sun at +X is on the right.
    left, right = img[42:48, 62:68].mean(), img[42:48, 92:98].mean()
    above = img[22:28, 77:83].mean()
    assert left < 0.6 * right and above == pytest.approx(right, rel=0.1)


# --- objects, glTF, models ---------------------------------------------------------------


def test_objects_and_motion_start_pose(probe):
    turned = {"size": [1, 2, 3], "position": [4, 5, 6], "rotation_deg": [10, 20, 30]}
    out = probe(
        scene_dict(
            objects=[
                {"id": "box", "type": "primitive", "shape": "cube", "scale": [2, 1, 0.5], **turned},
                {"id": "moved", "type": "primitive", "shape": "cube", **turned},
            ],
            motion=[
                {"object": "moved", "keyframes": [
                    {"t": 0.5, "position": [0, 1, 0]},
                    {"t": 1, "position": [9, 9, 9], "scale": [3, 3, 3]}]}
            ],
        )
    )  # fmt: skip
    got = {o["name"]: in_scene_axes(o["verts"]) for o in out["objects"]}
    corners = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) / 2
    rotation = np.array(rm.euler_matrix((10, 20, 30)))
    box = corners * (1, 2, 3) * (2, 1, 0.5) @ rotation.T + (4, 5, 6)
    assert same_points(got["box"], box)
    # Position from the first keyframe, scale from the later one, rotation from the object.
    assert same_points(got["moved"], corners * (3, 6, 9) @ rotation.T + (0, 1, 0))


@pytest.mark.parametrize("kind", ["gltf", "glb"])
def test_gltf_import(probe, tmp_path, kind):
    long_name = "wheel " * 20  # longer than Blender allows
    doc, data = triangle_doc(
        [
            {"name": "body", "translation": [1, 2, 3], "children": [1, 2], "camera": 0},
            {"name": long_name, "mesh": 0, "translation": [0, 0, 5]},
            {"name": "still", "mesh": 0, "scale": [2, 1, 1]},
            {"name": "hidden", "mesh": 0},
            {"name": "lamp", "extensions": {"KHR_lights_punctual": {"light": 0}}},
        ],
        scenes=[{"nodes": [0, 4]}, {"nodes": [3]}],
        cameras=[{"type": "perspective", "perspective": {"yfov": 1, "znear": 0.1}}],
        extensions={"KHR_lights_punctual": {"lights": [{"type": "point"}]}},
        extensionsUsed=["KHR_lights_punctual"],
    )
    if kind == "glb":
        write_glb(tmp_path / "s.glb", doc, data)
    else:
        write_gltf(tmp_path / "s.gltf", doc)
    out = probe(
        scene_dict(
            gltf={"uri": f"s.{kind}"},
            motion=[{"node": long_name, "keyframes": [{"t": 0, "rotation_deg": [0, 90, 0]}]}],
        )
    )
    assert out["cameras"] == 1 and out["lights"] == {}
    tri = np.array(TRIANGLE)
    wheel = tri @ np.array(rm.euler_matrix((0, 90, 0))).T + (1, 2, 8)
    got = sorted((in_scene_axes(o["verts"]) for o in out["objects"]), key=lambda v: v[:, 2].max())
    assert len(got) == 2  # nothing from the other glTF scene
    assert same_points(got[0], tri * (2, 1, 1) + (1, 2, 3))
    assert same_points(got[1], wheel)


def test_models_are_instanced_and_missing_ones_use_the_fallback(probe, tmp_path):
    doc, _ = triangle_doc([{"mesh": 0, "translation": [0, 0, 1]}])
    write_gltf(tmp_path / "tri.gltf", doc)
    fallback = {"type": "primitive", "shape": "cube", "size": [1, 4, 1]}
    out = probe(
        scene_dict(
            assets=[
                {"id": "tri", "type": "model", "uri": "tri.gltf", "licence": CC0,
                 "fallback": fallback},
                {"id": "tree", "type": "model", "uri": "tree.glb", "licence": CC0,
                 "fallback": fallback},
            ],
            objects=[
                {"id": "a", "type": "model", "asset": "tri", "position": [5, 0, 0],
                 "rotation_deg": [0, 90, 0]},
                {"id": "b", "type": "model", "asset": "tri", "scale": [1, 2, 1]},
                {"id": "c", "type": "model", "asset": "tree", "position": [0, 1, 0]},
            ],
        )
    )["objects"]  # fmt: skip
    assert len(out) == 3 and all(o["instance"] for o in out)
    assert len({o["mesh"] for o in out}) == 2  # both triangles share one mesh
    got = [in_scene_axes(o["verts"]) for o in out]
    tri = np.array(TRIANGLE) + (0, 0, 1)
    turned = tri @ np.array(rm.euler_matrix((0, 90, 0))).T + (5, 0, 0)
    assert any(same_points(v, turned) for v in got if len(v) == 3)
    assert any(same_points(v, tri * (1, 2, 1)) for v in got if len(v) == 3)
    cube = next(v for v in got if len(v) == 8)
    assert cube[:, 1].min() == pytest.approx(1) and cube[:, 1].max() == pytest.approx(5)


# --- materials ---------------------------------------------------------------------------


def looking_down(**parts):
    """A 2 x 2 m plane filling the middle of a square picture under even white light."""
    return scene_dict(
        clip={"duration_s": 1, "width": 64, "height": 64},
        world={"type": "color", "color": "#ffffff"},
        camera={
            "path": [{"t": 0, "position": [0, 4, 0], "look_at": [0, 0, 0]}],
            "lens_mm": 36,
            "sensor_mm": 18,
        },
        **parts,
    )


def test_color_texture_the_right_way_round(picture, tmp_path):
    texture = np.zeros((32, 32, 3), np.uint8)
    texture[:16, :16] = (0, 0, 255)  # top left red (BGR)
    texture[:16, 16:] = (0, 255, 0)  # top right green
    texture[16:, :16] = (255, 0, 0)  # bottom left blue
    cv2.imwrite(str(tmp_path / "t.png"), texture)
    asset = {"id": "t", "type": "texture", "uri": "t.png", "licence": CC0}
    asset["fallback"] = {"type": "color", "color": "#ff0000"}
    plane = {"id": "p", "type": "primitive", "shape": "plane", "size": [2, 1, 2]}
    plane["material"] = {"color": "#000000", "color_texture": "t", "roughness": 1}
    img = picture(looking_down(assets=[asset], objects=[plane]))
    # The plane spans the full 64 px. -Z is up in the picture, so v goes up.
    spots = [
        img[y - 4 : y + 4, x - 4 : x + 4].mean(axis=(0, 1)) for y in (16, 48) for x in (16, 48)
    ]
    assert [int(s.argmax()) for s in spots[:3]] == [0, 1, 2]
    assert spots[3].max() < 0.5 * spots[0].max()

    (tmp_path / "t.png").unlink()  # now the fallback colour covers the plane
    img = picture(looking_down(assets=[asset], objects=[plane]))
    middle = img[8:56, 8:56].mean(axis=(0, 1))
    assert middle[0] > 1.5 * middle[1]


def test_roughness_and_normal_textures_change_the_surface(picture, tmp_path):
    def shot(material, assets):
        plane = {"id": "p", "type": "primitive", "shape": "plane", "size": [2, 1, 2]}
        plane["material"] = {"color": "#ffffff", "metallic": 1, **material}
        lamp = {"id": "sun", "type": "sun", "elevation_deg": 90, "angular_size_deg": 5}
        scene = looking_down(assets=assets, objects=[plane], lights=[lamp])
        return picture({**scene, "world": {"type": "color", "color": "#000000"}}, 16).mean()

    def texture(name, rgb):
        cv2.imwrite(str(tmp_path / f"{name}.png"), np.full((8, 8, 3), rgb[::-1], np.uint8))
        fallback = {"type": "color", "color": "#808080"}
        return {"id": name, "type": "texture", "uri": f"{name}.png", "licence": CC0,
                "fallback": fallback}  # fmt: skip

    rough = shot({"roughness": 0.9}, [])
    by_texture = shot({"roughness": 0, "roughness_texture": "r"}, [texture("r", (0, 230, 0))])
    assert by_texture == pytest.approx(rough, rel=0.05)
    mirror = {"roughness": 0.15}
    tilted = shot({**mirror, "normal_texture": "n"}, [texture("n", (230, 128, 205))])
    flat = shot({**mirror, "normal_texture": "n"}, [texture("n", (128, 128, 255))])
    plain = shot(mirror, [])
    assert flat == pytest.approx(plain, rel=0.05) and tilted < 0.7 * plain


# --- world -------------------------------------------------------------------------------


def facing(azimuth, **parts):
    toward = [math.sin(math.radians(azimuth)), 1.2, -math.cos(math.radians(azimuth))]
    camera = {"path": [{"t": 0, "position": [0, 1, 0], "look_at": toward}]}
    clip = {"duration_s": 1, "width": 32, "height": 32}
    return scene_dict(clip=clip, camera=camera, **parts)


def test_hdri_direction_and_rotation(picture, tmp_path):
    image = np.full((64, 128, 3), 0.02, np.float32)
    image[:, 56:72] = (0.02, 0.02, 1)  # red stripe in the middle, which faces +X
    image[:, 88:104] = (0.02, 1, 0.02)  # green stripe a quarter turn further, facing +Z
    assert cv2.imwrite(str(tmp_path / "e.hdr"), image)
    asset = {"id": "e", "type": "hdri", "uri": "e.hdr", "licence": CC0}
    asset["fallback"] = {"type": "color", "color": "#0000ff"}

    def seen(azimuth, rotation):
        world = {"type": "hdri", "asset": "e", "rotation_deg": rotation}
        return picture(facing(azimuth, assets=[asset], world=world), 4)[12:20, 12:20].mean((0, 1))

    assert seen(90, 0).argmax() == 0 and seen(90, 0)[0] > 100
    assert seen(180, 0).argmax() == 1 and seen(180, 0)[1] > 100
    assert seen(130, 40)[0] > 100  # positive rotation is clockwise, like azimuth
    (tmp_path / "e.hdr").unlink()
    blue = seen(90, 0)
    assert blue.argmax() == 2 and blue[2] > 100


def test_sky_is_brightest_towards_its_sun_and_gets_no_direct_sunlight(picture):
    def brightness(azimuth):
        world = {"type": "sky", "sun_elevation_deg": 12, "sun_azimuth_deg": 60}
        return picture(facing(azimuth, world=world), 4).mean()

    to_sun = brightness(60)
    assert 90 < to_sun < 250
    assert to_sun > brightness(150) and to_sun > brightness(330) and to_sun > brightness(240)


# --- render_still and the command line ----------------------------------------------------


def test_courtyard_example(blender, tmp_path):
    out = tmp_path / "c.png"
    result = render_still(
        EXAMPLES / "courtyard.scene.json", out, scale=0.25, samples=16, blender=blender, timeout=240
    )
    assert (result.frame.width, result.frame.height) == (240, 135)
    assert [i.path for i in result.warnings] == ["assets[0].uri"]
    img = cv2.imread(str(out)).astype(float)[..., ::-1]
    pyramid = img[75:85, 110:120].mean(axis=(0, 1))
    crate = img[85:95, 32:42].mean(axis=(0, 1))
    sky = img[2:10].mean(axis=(0, 1))
    assert pyramid[0] > 1.5 * pyramid[2] and crate[0] > 1.3 * crate[2]
    assert 60 < sky.mean() < 240 and np.ptp(sky) < 40


def test_unreadable_image_is_an_error(blender, tmp_path):
    (tmp_path / "t.png").write_bytes(b"not a picture")
    asset = {"id": "t", "type": "texture", "uri": "t.png", "licence": CC0}
    asset["fallback"] = {"type": "color", "color": "#ff0000"}
    plane = {"id": "p", "type": "primitive", "shape": "plane", "material": {"color_texture": "t"}}
    path = write_scene(tmp_path, scene_dict(assets=[asset], objects=[plane]))
    with pytest.raises(BlenderError, match="cannot read image"):
        render_still(path, tmp_path / "o.png", blender=blender, timeout=120)
    assert not (tmp_path / "o.png").exists()


def test_bad_input_fails_before_blender_starts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sr, "render_frame", lambda *a, **k: pytest.fail("started Blender"))
    path = write_scene(tmp_path, scene_dict(clip={"duration_s": -1}))
    with pytest.raises(SceneFileError, match="clip.duration_s"):
        render_still(path, tmp_path / "o.png")
    assert main(["still", str(path)]) == 1
    assert "clip.duration_s" in capsys.readouterr().err
    path = write_scene(tmp_path, scene_dict())
    for scale in (0, -1, float("nan"), 99):
        with pytest.raises(ValueError, match="scale"):
            render_still(path, tmp_path / "o.png", scale=scale)
    doc, _ = triangle_doc([{"mesh": 0}], scene=7)
    write_gltf(tmp_path / "s.gltf", doc)
    path = write_scene(tmp_path, scene_dict(gltf={"uri": "s.gltf"}))
    with pytest.raises(SceneFileError, match="not a valid glTF"):
        render_still(path, tmp_path / "o.png")


def test_model_with_missing_buffer_is_reported(tmp_path):
    doc, _ = triangle_doc([{"mesh": 0}], uri="gone.bin")
    write_gltf(tmp_path / "m.gltf", doc)
    asset = {"id": "m", "type": "model", "uri": "m.gltf", "licence": CC0}
    asset["fallback"] = {"type": "primitive", "shape": "cube"}
    path = write_scene(tmp_path, scene_dict(assets=[asset]))
    with pytest.raises(SceneFileError, match=r"assets\[0\].uri: buffers entry 'gone.bin'"):
        load_scene_issues(path)


def test_cli_still(tmp_path, monkeypatch, capsys):
    calls = {}

    def fake(script, out, settings, params, **kwargs):
        calls.update(script=script, out=Path(out), settings=settings, params=params)
        return sr.FrameResult(Path(out), settings.width, settings.height, "5.3", 1.5)

    monkeypatch.setattr(sr, "render_frame", fake)
    monkeypatch.setenv("REELFORGE_RENDERS", str(tmp_path))
    scene = str(EXAMPLES / "courtyard.scene.json")
    assert main(["still", scene, "--scale", "0.5", "--samples", "3", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["width"], report["height"]) == (480, 270) and len(report["warnings"]) == 1
    assert calls["script"] == sr.BUILD_SCENE and calls["out"] == tmp_path / "courtyard.png"
    assert (calls["settings"].samples, calls["settings"].seed) == (3, 7)
    assert calls["params"]["files"] == {"evening-hdri": None}
    assert main(["still", scene]) == 0
    captured = capsys.readouterr()
    assert "960x540" in captured.out and "fallback" in captured.err
