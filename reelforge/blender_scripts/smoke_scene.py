# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Tiny test scene (runs inside Blender): red cube left, blue sphere right, sun, grey floor."""

import math

import bmesh
import bpy


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:  # Blender before 5.0 starts materials without nodes
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.6
    return mat


def add(name, make, location, rgb):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    make(bm)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material(name, rgb))
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)


def build(params):
    scene = bpy.context.scene
    add("floor", lambda bm: bmesh.ops.create_grid(bm, size=20), (0, 0, 0), (0.4, 0.4, 0.4))
    add("cube", lambda bm: bmesh.ops.create_cube(bm, size=1.6), (-1.3, 0, 0.8), (0.8, 0.03, 0.03))
    add(
        "sphere",
        lambda bm: bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=0.9),
        (1.3, 0, 0.9),
        (0.03, 0.08, 0.8),
    )

    world = bpy.data.worlds.new("sky")
    if world.node_tree is None:
        world.use_nodes = True
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.5, 0.65, 0.9, 1.0)
    background.inputs["Strength"].default_value = 0.4
    scene.world = world

    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = params.get("sun_strength", 3.0)
    sun.data.angle = math.radians(0.53)
    sun.rotation_euler = (math.radians(45), 0, math.radians(30))
    scene.collection.objects.link(sun)

    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    cam.data.lens = 35
    cam.location = (0, -7, 1.8)
    cam.rotation_euler = (math.radians(83), 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
