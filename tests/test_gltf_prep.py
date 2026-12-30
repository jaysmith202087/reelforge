# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
import json
import struct
from urllib.parse import unquote

import pytest

from reelforge.gltf_prep import prepare_gltf
from reelforge.scene_file import read_gltf
from tests.gltf_files import triangle_doc, write_glb, write_gltf


def test_scene_file_decides_cameras_lights_and_animations(tmp_path):
    lights = {"KHR_lights_punctual": {"lights": [{"type": "point"}]}}
    doc, _ = triangle_doc(
        [
            {"name": "cam", "camera": 0, "children": [1]},
            {"name": "lamp", "extensions": {"KHR_lights_punctual": {"light": 0}}, "mesh": 0},
        ],
        cameras=[{"type": "perspective", "perspective": {"yfov": 1, "znear": 0.1}}],
        animations=[{"channels": [], "samplers": []}],
        extensions=lights,
        extensionsUsed=["KHR_lights_punctual"],
    )
    source = write_gltf(tmp_path / "a.gltf", doc)
    before = source.read_bytes()
    (tmp_path / "work").mkdir()
    result = prepare_gltf(source, tmp_path / "work", "scene")
    clean = read_gltf(result.path)
    assert source.read_bytes() == before
    assert not {"cameras", "animations"} & clean.keys() and clean["extensions"] == {}
    cam, lamp = clean["nodes"]
    assert "camera" not in cam and cam["children"] == [1]
    assert lamp["extensions"] == {} and lamp["mesh"] == 0
    assert result.nodes == {"cam": cam["name"], "lamp": lamp["name"]}


def test_only_the_default_scene_is_kept_and_repeated_names_are_left_out(tmp_path):
    doc, _ = triangle_doc([{"name": "x", "mesh": 0}, {"name": "x", "mesh": 0}, {"mesh": 0}])
    doc["scenes"], doc["scene"] = [{"nodes": [0]}, {"nodes": [1], "name": "main"}], 1
    result = prepare_gltf(write_gltf(tmp_path / "a.gltf", doc), tmp_path, "b")
    clean = read_gltf(result.path)
    assert clean["scenes"] == [{"nodes": [1], "name": "main"}] and clean["scene"] == 0
    assert [("mesh" in n) for n in clean["nodes"]] == [False, True, False]
    assert len({n["name"] for n in clean["nodes"]}) == 3
    assert result.nodes == {}


def test_links_become_absolute(tmp_path):
    folder = tmp_path / "with space #1"
    folder.mkdir()
    doc, data = triangle_doc([{"mesh": 0}], uri="my%20data.bin")
    (folder / "my data.bin").write_bytes(data)
    result = prepare_gltf(write_gltf(folder / "a.gltf", doc), tmp_path, "b")
    uri = read_gltf(result.path)["buffers"][0]["uri"]
    assert unquote(uri) == (folder / "my data.bin").resolve().as_posix() and "#" not in uri


def test_glb_keeps_its_binary_chunk(tmp_path):
    doc, data = triangle_doc([{"name": "a", "mesh": 0}])
    result = prepare_gltf(write_glb(tmp_path / "a.glb", doc, data), tmp_path, "b")
    assert result.path.suffix == ".glb"
    raw = result.path.read_bytes()
    assert read_gltf(result.path)["nodes"][0]["name"] == result.nodes["a"]
    assert struct.unpack_from("<I", raw, 8)[0] == len(raw) and len(raw) % 4 == 0
    assert raw.endswith(struct.pack("<I4s", len(data), b"BIN\0") + data)


@pytest.mark.parametrize(
    "change",
    [
        {"scene": 4},
        {"scenes": [{"nodes": [9]}]},
        {"nodes": ["not a node"]},
        {"scenes": [{"nodes": [0]}], "skins": [{}]},
        {"buffers": [{"uri": "../outside.bin"}]},
    ],
)
def test_damaged_files_raise_value_error(tmp_path, change):
    doc, _ = triangle_doc([{"mesh": 0}])
    source = tmp_path / "a.gltf"
    source.write_text(json.dumps({**doc, **change}))
    with pytest.raises(ValueError):
        prepare_gltf(source, tmp_path, "b")
