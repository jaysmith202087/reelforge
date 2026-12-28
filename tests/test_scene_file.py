# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import copy
import hashlib
import json
import struct

import pytest
from jsonschema import Draft202012Validator

from reelforge.cli import main
from reelforge.paths import REPO_ROOT
from reelforge.scene_file import (
    SceneFileError,
    frame_count,
    load_scene,
    load_schema,
    normalise,
    read_gltf,
    resolve_uri,
    validate,
    validate_file,
)

EXAMPLES = sorted((REPO_ROOT / "examples" / "scenes").glob("*.scene.json"))
LICENCE = {"name": "CC0-1.0", "source": "test"}
GLTF = {"asset": {"version": "2.0"}, "nodes": [{"name": "door"}, {"name": "x"}, {"name": "x"}]}


def key(t=0, **extra):
    return {"t": t, "position": [4, 1.6, 5], "look_at": [0, 0.5, 0], **extra}


def scene(**extra):
    return {
        "format": "reelforge-scene",
        "version": 0,
        "clip": {"duration_s": 2},
        "camera": {"path": [key()]},
        **extra,
    }


def texture(asset_id="wood", uri="wood.png", **extra):
    fallback = {"type": "color", "color": "#8a6a45"}
    return {
        "id": asset_id, "type": "texture", "uri": uri, "licence": LICENCE, "fallback": fallback,
        **extra,
    }  # fmt: skip


def cube(**extra):
    return {"id": "box", "type": "primitive", "shape": "cube", **extra}


def errors(value, **kwargs):
    return [(i.path, i.message) for i in validate(value, **kwargs) if i.severity == "error"]


def warnings(value, **kwargs):
    return [(i.path, i.message) for i in validate(value, **kwargs) if i.severity == "warning"]


def assert_error(value, path, text, **kwargs):
    found = errors(value, **kwargs)
    assert any(p == path and text in m for p, m in found), found


# --- schema and defaults ---


def test_schema_is_valid_json_schema():
    Draft202012Validator.check_schema(load_schema())


def test_every_tagged_union_has_distinct_types():
    """The error reporting and default filling both rely on this."""
    schema = load_schema()

    def resolve(node):
        while "$ref" in node:
            node = schema["$defs"][node["$ref"].removeprefix("#/$defs/")]
        return node

    def walk(node):
        if isinstance(node, dict):
            if "oneOf" in node:
                yield [resolve(v)["properties"]["type"]["const"] for v in node["oneOf"]]
            for v in node.values():
                yield from walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v)

    unions = list(walk(schema))
    assert len(unions) == 5
    assert all(len(names) == len(set(names)) for names in unions)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_are_valid_and_normalise_cleanly(path):
    full = load_scene(path)
    assert errors(full, base=path.parent) == []
    assert normalise(full) == full


def test_examples_exist():
    assert {p.name for p in EXAMPLES} >= {"minimal.scene.json", "courtyard.scene.json"}


def test_defaults_are_filled_without_touching_the_input():
    raw = scene(
        assets=[
            {
                "id": "chair", "type": "model", "uri": "chair.glb", "licence": LICENCE,
                "fallback": {"type": "primitive", "shape": "cube"},
            }
        ],
        lights=[{"id": "sun", "type": "sun"}],
        objects=[cube(), {"id": "c", "type": "model", "asset": "chair"}],
    )  # fmt: skip
    before = copy.deepcopy(raw)
    full = normalise(raw)
    assert raw == before
    assert full["clip"] == {"duration_s": 2, "width": 1920, "height": 1080, "fps": 24}
    assert full["world"] == {
        "type": "sky", "sun_elevation_deg": 35, "sun_azimuth_deg": 135, "strength": 1,
    }  # fmt: skip
    assert (full["camera"]["lens_mm"], full["camera"]["sensor_mm"]) == (35, 36)
    assert full["camera"]["shutter_angle_deg"] == 180
    assert full["camera"]["f_stop"] is None
    assert full["camera"]["path"][0]["interpolation"] == "ease"
    assert full["lights"][0]["irradiance_w_m2"] == 3
    assert full["objects"][0]["material"] == {"color": "#808080", "roughness": 0.5, "metallic": 0}
    assert "material" not in full["objects"][1]
    assert full["assets"][0]["fallback"]["size"] == [1, 1, 1]
    assert full["post"]["grain"] == 0
    # Optional fields with a meaning when absent stay absent.
    assert "focus_distance_m" not in full["camera"]
    assert "gltf" not in full


def test_defaults_are_not_shared_between_scenes():
    normalise(scene())["lights"].append("x")
    assert normalise(scene())["lights"] == []


@pytest.mark.parametrize(
    ("duration", "fps", "frames"),
    [(2, 24, 48), (1, 23.976, 24), (0.5, 25, 13), (0.001, 24, 1), (10, 29.97, 300)],
)
def test_frame_count(duration, fps, frames):
    clip = {"duration_s": duration, "fps": fps}
    assert frame_count(normalise(scene(clip=clip))) == frames


# --- schema errors ---


@pytest.mark.parametrize(
    ("change", "path", "text"),
    [
        ({"format": "other"}, "format", "reelforge-scene"),
        ({"version": 1}, "version", "not supported"),
        ({"version": False}, "version", "not supported"),
        ({"clip": {}}, "clip", "duration_s"),
        ({"clip": {"duration_s": 0}}, "clip.duration_s", "less than or equal"),
        ({"clip": {"duration_s": 1, "width": 961}}, "clip.width", "multiple of 2"),
        ({"camera": {"path": []}}, "camera.path", "non-empty"),
        ({"camera": {"path": [key()], "lens": 50}}, "camera", "'lens' was unexpected"),
        ({"camera": {"path": [key()], "f_stop": 0}}, "camera.f_stop", "minimum"),
        ({"camera": {"path": [key()], "shutter_angle_deg": 361}}, "camera.shutter_angle_deg", "36"),
        ({"camera": {"path": [key(t=-1)]}}, "camera.path[0].t", "minimum"),
        ({"camera": {"path": [key(interpolation="fast")]}}, "camera.path[0].interpolation", "ease"),
        ({"objects": [cube(size=[1, 0, 1])]}, "objects[0].size[1]", "minimum"),
        ({"objects": [cube(position=[1, 2])]}, "objects[0].position", "too short"),
        ({"objects": [cube(material={"color": "red"})]}, "objects[0].material.color", "match"),
        ({"objects": [{**cube(), "id": "a\n"}]}, "objects[0].id", "match"),
        ({"post": {"grain": 2}}, "post.grain", "maximum"),
        ({"post": {"grain": True}}, "post.grain", "number"),
    ],
)
def test_schema_errors_name_the_field(change, path, text):
    assert_error(scene(**change), path, text)


def test_union_errors_are_specific():
    assert_error(scene(lights=[{"id": "a", "type": "laser"}]), "lights[0]", "sun, point, spot")
    assert_error(scene(lights=[{"id": "a"}]), "lights[0]", "type is missing")
    found = errors(scene(lights=[{"id": "a", "type": "point", "position": [0, 1, 0]}]))
    assert found == [("lights[0]", "'power_w' is a required property")]


def test_nested_union_errors_are_specific():
    bad = {
        "id": "h", "type": "hdri", "uri": "a.hdr", "licence": LICENCE,
        "fallback": {"type": "color", "color": "blue"},
    }  # fmt: skip
    found = errors(scene(assets=[bad]))
    assert [p for p, _ in found] == ["assets[0].fallback.color"]


def test_assets_need_licence_and_fallback():
    asset = texture()
    del asset["licence"], asset["fallback"]
    text = " ".join(m for _, m in errors(scene(assets=[asset])))
    assert "'licence'" in text and "'fallback'" in text


def test_not_an_object():
    assert errors([]) == [("", "a scene file must be a JSON object")]


def test_non_finite_numbers_are_rejected():
    assert_error(scene(extras={"a": [float("nan")]}), "extras.a[0]", "finite")
    assert_error(scene(clip={"duration_s": float("inf")}), "clip.duration_s", "finite")


def test_extreme_nesting_is_an_error_not_a_crash():
    deep = []
    for _ in range(100_000):
        deep = [deep]
    assert errors(scene(extras={"a": deep})) == [("", "nested too deeply")]


# --- rules across fields ---


def test_keyframe_times():
    assert_error(scene(camera={"path": [key(1), key(1)]}), "camera.path[1].t", "increase")
    late = scene(camera={"path": [key(0), key(3)]})
    assert errors(late) == []
    assert warnings(late)[0][0] == "camera.path[1].t"


def test_camera_aim_rules():
    neither = {"t": 0, "position": [0, 0, 0]}
    turned = {**neither, "rotation_deg": [0, 90, 0]}
    assert_error(scene(camera={"path": [neither]}), "camera.path[0]", "exactly one")
    assert_error(scene(camera={"path": [{**key(), **turned}]}), "camera.path[0]", "exactly one")
    assert_error(scene(camera={"path": [key(), {**turned, "t": 1}]}), "camera.path", "not both")
    assert_error(
        scene(camera={"path": [{**turned, "roll_deg": 5}]}), "camera.path[0].roll_deg", "look_at"
    )
    same = {"t": 0, "position": [1, 1, 1], "look_at": [1, 1, 1]}
    assert_error(scene(camera={"path": [same]}), "camera.path[0].look_at", "different point")


def test_depth_of_field_needs_a_focus_distance():
    turned = {"t": 0, "position": [0, 0, 0], "rotation_deg": [0, 90, 0]}
    assert_error(scene(camera={"f_stop": 2, "path": [turned]}), "camera.path[0]", "focus_distance")
    assert errors(scene(camera={"path": [turned]})) == []
    assert errors(scene(camera={"f_stop": 2, "focus_distance_m": 3, "path": [turned]})) == []
    assert errors(scene(camera={"f_stop": 2, "path": [key()]})) == []


def test_clip_planes_use_defaults():
    cam = {"path": [key()], "clip_far_m": 0.01}
    assert_error(scene(camera=cam), "camera.clip_near_m", "smaller")


def test_lights():
    both = {"id": "a", "type": "sun", "color": "#ffffff", "temperature_k": 5000}
    assert_error(scene(lights=[both]), "lights[0]", "not both")
    sun = {"id": "a", "type": "sun"}
    assert_error(scene(lights=[sun, sun]), "lights[1].id", "duplicate")
    dark = {"type": "color", "color": "#000000", "strength": 0}
    assert warnings(scene(world=dark))[0][0] == "lights"
    assert warnings(scene(world=dark, lights=[sun])) == []


def test_asset_references():
    wood = cube(material={"color_texture": "wood"})
    assert_error(scene(objects=[wood]), "objects[0].material.color_texture", "no asset")
    assert errors(scene(objects=[wood], assets=[texture()])) == []
    wrong = scene(world={"type": "hdri", "asset": "wood"}, assets=[texture()])
    assert_error(wrong, "world.asset", "is a texture, expected hdri")
    assert warnings(scene(assets=[texture()]))[0][0] == "assets[0]"


def test_motion_targets():
    keys = [{"t": 0, "position": [0, 0, 0]}]
    assert_error(scene(motion=[{"keyframes": keys}]), "motion[0]", "exactly one")
    assert_error(scene(motion=[{"object": "no", "keyframes": keys}]), "motion[0].object", "no obj")
    assert_error(scene(motion=[{"node": "door", "keyframes": keys}]), "motion[0].node", "no gltf")
    track = {"object": "box", "keyframes": keys}
    assert errors(scene(objects=[cube()], motion=[track])) == []
    assert_error(scene(objects=[cube()], motion=[track, track]), "motion[1]", "already")
    empty = {"object": "box", "keyframes": [{"t": 0}]}
    assert_error(scene(objects=[cube()], motion=[empty]), "motion[0].keyframes[0]", "position")


# --- files ---


@pytest.mark.parametrize(
    "uri", ["../a.gltf", "x/../../a", "/etc/passwd", "C:/a", "http://x/a", "a\\b", "cache:../a",
            "cache:", "cache:/a", "a\0b"],
)  # fmt: skip
def test_uris_cannot_leave_their_folder(uri, tmp_path):
    with pytest.raises(ValueError):
        resolve_uri(uri, tmp_path, tmp_path / "cache")


def test_symlinks_cannot_leave_their_folder(tmp_path):
    base = tmp_path / "scene"
    base.mkdir()
    (base / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        resolve_uri("link/secret", base)


def test_uri_roots(tmp_path):
    cache = tmp_path / "cache"
    assert resolve_uri("m/a.glb", tmp_path) == tmp_path.resolve() / "m" / "a.glb"
    assert resolve_uri("cache:a.hdr", tmp_path, cache) == cache.resolve() / "a.hdr"


def test_cache_uri_honours_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("REELFORGE_CACHE", str(tmp_path / "c"))
    assert resolve_uri("cache:a.hdr", tmp_path) == (tmp_path / "c").resolve() / "a.hdr"


def make_glb(doc):
    body = json.dumps(doc).encode()
    body += b" " * (-len(body) % 4)
    head = struct.pack("<4sII", b"glTF", 2, 20 + len(body))
    return head + struct.pack("<I4s", len(body), b"JSON") + body


def test_gltf_and_glb_are_read(tmp_path):
    (tmp_path / "a.gltf").write_text(json.dumps(GLTF))
    (tmp_path / "a.glb").write_bytes(make_glb(GLTF))
    assert read_gltf(tmp_path / "a.gltf") == read_gltf(tmp_path / "a.glb") == GLTF


@pytest.mark.parametrize(
    "data",
    [b"", b"glTF", b"not json", b"[]", b"{}", b"\xff\xfe\x00", b'{"asset": {"version": "1.0"}}',
     make_glb(GLTF)[:-4], b"glTF" + struct.pack("<II", 1, 20) + bytes(8)],
)  # fmt: skip
def test_bad_gltf_is_an_issue_not_a_crash(data, tmp_path):
    (tmp_path / "a.gltf").write_bytes(data)
    found = errors(scene(gltf={"uri": "a.gltf"}), base=tmp_path)
    assert [p for p, _ in found] == ["gltf.uri"]


def test_gltf_file_checks(tmp_path):
    ref = {"uri": "a.gltf"}
    assert_error(scene(gltf=ref), "gltf.uri", "not found", base=tmp_path)
    assert errors(scene(gltf=ref)) == []  # no base folder: files are not checked
    doc = {
        **GLTF,
        "buffers": [{"uri": "my%20mesh.bin"}, {"uri": "data:,x"}, {"uri": "gone.bin"}],
        "images": [{"uri": "../secret.png"}],
    }
    (tmp_path / "a.gltf").write_text(json.dumps(doc))
    (tmp_path / "my mesh.bin").write_bytes(b"0")
    text = [m for _, m in errors(scene(gltf=ref), base=tmp_path)]
    assert len(text) == 2 and "gone.bin" in text[0] and ".." in text[1]
    wrong_hash = {**ref, "sha256": "0" * 64}
    assert_error(scene(gltf=wrong_hash), "gltf.sha256", "does not match", base=tmp_path)


def test_motion_nodes_must_be_unambiguous(tmp_path):
    (tmp_path / "a.gltf").write_text(json.dumps(GLTF))

    def moving(name):
        track = {"node": name, "keyframes": [{"t": 0, "scale": [1, 1, 1]}]}
        return scene(gltf={"uri": "a.gltf"}, motion=[track])

    assert errors(moving("door"), base=tmp_path) == []
    assert_error(moving("gate"), "motion[0].node", "no node named", base=tmp_path)
    assert_error(moving("x"), "motion[0].node", "2 nodes named", base=tmp_path)


def test_asset_files(tmp_path):
    def with_asset(**extra):
        wood = cube(material={"color_texture": "wood"})
        return scene(objects=[wood], assets=[texture(**extra)])

    # A missing asset is only a warning, because every asset has a fallback.
    assert errors(with_asset(), base=tmp_path) == []
    assert "fallback" in warnings(with_asset(), base=tmp_path)[0][1]
    (tmp_path / "wood.png").write_bytes(b"png")
    good = hashlib.sha256(b"png").hexdigest()
    assert validate(with_asset(sha256=good), base=tmp_path) == []
    assert_error(with_asset(sha256="0" * 64), "assets[0].sha256", "match", base=tmp_path)
    assert_error(with_asset(uri="../x.png"), "assets[0].uri", "..", base=tmp_path)


# --- reading and CLI ---


@pytest.mark.parametrize(
    ("text", "reason"),
    [("{", "not valid JSON"), ('{"a": NaN}', "NaN"), ('{"a": 1, "a": 2}', "duplicate key 'a'")],
)
def test_strict_json(text, reason, tmp_path):
    path = tmp_path / "s.json"
    path.write_text(text)
    with pytest.raises(SceneFileError, match=reason):
        validate_file(path)


def test_load_scene_reports_all_errors(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(scene(post={"grain": 2, "bloom": -1})))
    with pytest.raises(SceneFileError) as exc:
        load_scene(path)
    assert "post.grain" in str(exc.value) and "post.bloom" in str(exc.value)
    assert len(exc.value.issues) == 2


def test_cli_validate(tmp_path, capsys):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(scene(assets=[texture()])))
    bad.write_text(json.dumps(scene(version=9)))
    assert main(["validate", str(good)]) == 0
    assert "warning: assets[0]" in capsys.readouterr().out
    assert main(["validate", "--strict", str(good)]) == 1
    capsys.readouterr()
    assert main(["validate", "--json", str(good), str(bad), str(tmp_path / "none.json")]) == 1
    rows = json.loads(capsys.readouterr().out)
    assert [r["valid"] for r in rows] == [True, False, False]
    assert rows[1]["issues"][0]["path"] == "version"


def test_cli_no_files_skips_disk_checks(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(scene(gltf={"uri": "gone.glb"})))
    assert main(["validate", str(path)]) == 1
    assert main(["validate", "--no-files", str(path)]) == 0
