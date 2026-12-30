# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Make a private copy of a glTF file that Blender imports the way the scene format says.

The copy differs from the original in a few ways:

- cameras, lights and animations are gone, because the scene file decides those;
- nodes outside the default scene are emptied, as Three.js does not show them either;
- every node has a unique name, so a motion track finds its object no matter how Blender
  shortens or numbers names;
- links to buffers and images are absolute, so the copy can live in a temporary folder.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from reelforge.scene_file import read_gltf, resolve_uri

_LIGHTS = "KHR_lights_punctual"


@dataclass(frozen=True)
class PreparedGltf:
    path: Path
    nodes: dict[str, str]  # glTF node name -> object name in Blender; unique names only


def _scene_nodes(doc: dict[str, Any]) -> set[int]:
    """Indices of the nodes that belong to the default scene, plus joints of skeletons."""
    nodes, scenes = doc.get("nodes", []), doc.get("scenes")
    if not scenes:
        return set(range(len(nodes)))
    todo = list(scenes[doc.get("scene", 0)].get("nodes", []))
    todo += [j for skin in doc.get("skins", []) for j in skin["joints"]]
    found: set[int] = set()
    while todo:
        index = todo.pop()
        if index not in found:
            found.add(index)
            todo += nodes[index].get("children", [])
    return found


def _rewrite(doc: dict[str, Any], folder: Path) -> dict[str, str]:
    keep = _scene_nodes(doc)
    names: dict[str, list[str]] = {}
    for index, node in enumerate(doc.get("nodes", [])):
        unique = f"node{index:06d}"
        if "name" in node:
            names.setdefault(node["name"], []).append(unique)
        if index not in keep:
            node.clear()
        node["name"] = unique
        node.pop("camera", None)
        node.get("extensions", {}).pop(_LIGHTS, None)
    if doc.get("scenes"):
        doc["scenes"], doc["scene"] = [doc["scenes"][doc.get("scene", 0)]], 0
    for key in ("cameras", "animations"):
        doc.pop(key, None)
    doc.get("extensions", {}).pop(_LIGHTS, None)
    for item in [*doc.get("buffers", []), *doc.get("images", [])]:
        uri = item.get("uri")
        if uri is not None and not uri.startswith("data:"):
            item["uri"] = quote(resolve_uri(unquote(uri), folder).as_posix(), safe="/:")
    return {name: found[0] for name, found in names.items() if len(found) == 1}


def prepare_gltf(source: Path, folder: Path, stem: str) -> PreparedGltf:
    """Write the cleaned copy of ``source`` into ``folder``. Raises ``ValueError`` if damaged."""
    source = Path(source)
    doc = read_gltf(source)
    try:
        nodes = _rewrite(doc, source.resolve().parent)
    except (AttributeError, IndexError, KeyError, TypeError) as exc:
        raise ValueError(f"{source.name} is not a valid glTF file ({exc!r})") from exc
    text = json.dumps(doc).encode("utf-8")
    data = source.read_bytes()
    if data[:4] != b"glTF":
        out = folder / f"{stem}.gltf"
        out.write_bytes(text)
        return PreparedGltf(out, nodes)
    # Same .glb with its JSON chunk swapped; the binary chunk follows unchanged.
    rest = data[20 + struct.unpack_from("<I", data, 12)[0] :]
    text += b" " * (-len(text) % 4)
    out = folder / f"{stem}.glb"
    out.write_bytes(
        struct.pack("<4sII", b"glTF", 2, 20 + len(text) + len(rest))
        + struct.pack("<I4s", len(text), b"JSON")
        + text
        + rest
    )
    return PreparedGltf(out, nodes)
