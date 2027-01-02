# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Builds a scene like ``build_scene.py``, but every surface glows in its own flat colour.

Without shadows, shading and noise only outlines are left, which ``scripts/check_parity.py``
compares with the viewer's.
"""

import bpy
from build_scene import build as build_scene
from build_scene import find_node


def make_flat(material):
    """Show the base colour (or its texture) as it is, whatever light falls on it."""
    tree = material.node_tree
    bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if tree else None
    if bsdf is None:
        return  # for example glTF materials without lighting, which are flat already
    color = bsdf.inputs["Base Color"]
    glow = tree.nodes.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = color.default_value
    if color.is_linked:
        tree.links.new(color.links[0].from_socket, glow.inputs["Color"])
    surface = find_node(tree, "OUTPUT_MATERIAL").inputs["Surface"]
    tree.links.new(glow.outputs["Emission"], surface)


def build(params):
    build_scene(params)
    for material in bpy.data.materials:
        make_flat(material)
