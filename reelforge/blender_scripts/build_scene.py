# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Builds a ReelForge scene file inside Blender. Started by ``reelforge.scene_render``.

``params`` holds ``scene`` (a scene with every default filled in), ``gltf`` (``None``, or
``path`` and ``nodes``: glTF node name -> object name) and ``files`` (asset id -> path, or
``None`` when the fallback must be used). The scene is posed at the start of the clip.
"""

import math

import bpy
import rf_math as rm
import rf_shapes
from mathutils import Matrix

# Blender's physical skies are in their own large units. These factors scale them so that at
# strength 1 the sun that belongs to the sky (at 35 degrees) would give 3 W/m2, which is the
# scene format's default sun. Measured with a white diffuse plane, sun disc on minus off.
SKY_SCALE = {"MULTIPLE_SCATTERING": 3 / 130.3, "SINGLE_SCATTERING": 3 / 119.4}
SKY_SCALE["NISHITA"] = SKY_SCALE["SINGLE_SCATTERING"]  # its name before Blender 5.0


# --- helpers -----------------------------------------------------------------------------


def with_nodes(block):
    """Node tree of a material or world, starting it if this Blender did not."""
    if block.node_tree is None:  # Blender before 5.0
        block.use_nodes = True
    return block.node_tree


def find_node(tree, kind):
    return next(n for n in tree.nodes if n.type == kind)


def load_image(path, data):
    """Load an image; ``data`` is True for roughness and normals, which are not colours."""
    image = bpy.data.images.load(path, check_existing=False)
    if 0 in image.size:
        raise RuntimeError(f"cannot read image {path}")
    if data:
        image.colorspace_settings.name = "Non-Color"
    return image


def link(obj, collection=None):
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def place(obj, position=None, rotation_deg=None, scale=None):
    """Set the given channels, in scene axes, on an object with a converted mesh."""
    if position is not None:
        obj.location = rm.to_blender(position)
    if rotation_deg is not None:
        rotation = rm.object_rotation(rm.euler_matrix(rotation_deg))
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = Matrix(rotation).to_quaternion()
    if scale is not None:
        obj.scale = (scale[0], scale[2], scale[1])


def place_aimed(obj, position, rotation):
    """Place a camera or light, which look along local -Z in both programs."""
    obj.location = rm.to_blender(position)
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Matrix(rm.aim_rotation(rotation)).to_quaternion()


# --- objects -----------------------------------------------------------------------------


class Textures:
    """Resolves texture assets to an image or to their fallback colour."""

    def __init__(self, assets, files):
        self.assets, self.files, self.loaded = assets, files, {}

    def connect(self, tree, asset_id, data):
        """Return ``(node, None)`` for a texture on disk, or ``(None, fallback hex colour)``."""
        path = self.files.get(asset_id)
        if path is None:
            return None, self.assets[asset_id]["fallback"]["color"]
        key = (asset_id, data)
        if key not in self.loaded:
            self.loaded[key] = load_image(path, data)
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = self.loaded[key]
        return node, None


def make_material(name, spec, textures):
    material = bpy.data.materials.new(name)
    tree = with_nodes(material)
    bsdf = find_node(tree, "BSDF_PRINCIPLED")
    color, roughness = spec["color"], spec["roughness"]

    if "color_texture" in spec:
        node, fallback = textures.connect(tree, spec["color_texture"], data=False)
        if node:
            tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            color = fallback
    if "roughness_texture" in spec:
        node, fallback = textures.connect(tree, spec["roughness_texture"], data=True)
        if node:  # green channel, as in glTF; grey images hold the same value in all three
            split = tree.nodes.new("ShaderNodeSeparateColor")
            tree.links.new(node.outputs["Color"], split.inputs["Color"])
            tree.links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
        else:
            roughness = rm.hex_to_rgb(fallback)[1]
    if "normal_texture" in spec:
        node, _ = textures.connect(tree, spec["normal_texture"], data=True)
        if node:  # without the file the surface stays flat
            normal = tree.nodes.new("ShaderNodeNormalMap")
            tree.links.new(node.outputs["Color"], normal.inputs["Color"])
            tree.links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Base Color"].default_value = (*rm.hex_to_linear(color), 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = spec["metallic"]
    return material


def make_primitive(name, shape, size, material, on_base=False):
    data = rf_shapes.shape(shape, size)
    lift = size[1] / 2 if on_base and shape != "plane" else 0.0
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([rm.to_blender((x, y + lift, z)) for x, y, z in data.verts], [], data.faces)
    mesh.polygons.foreach_set("use_smooth", data.smooth)
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", [c for face in data.uvs for uv in face for c in uv])
    mesh.materials.append(material)
    mesh.update()
    return bpy.data.objects.new(name, mesh)


def import_gltf(path):
    """Import a glTF file prepared by ``reelforge.gltf_prep`` and return the new objects."""
    before = set(bpy.data.objects)
    result = bpy.ops.import_scene.gltf(filepath=path)
    if "FINISHED" not in result:
        raise RuntimeError(f"Blender could not import {path}")
    return [o for o in bpy.data.objects if o not in before]


class Models:
    """Places model assets. Each file is imported once and instanced, which saves memory."""

    def __init__(self, assets, files, textures):
        self.assets, self.files, self.textures = assets, files, textures
        self.collections = {}

    def _collection(self, asset_id):
        if asset_id in self.collections:
            return self.collections[asset_id]
        collection = bpy.data.collections.new(f"model {asset_id}")
        path = self.files.get(asset_id)
        if path is None:
            fallback = self.assets[asset_id]["fallback"]
            look = {"color": fallback["color"], "roughness": 0.5, "metallic": 0.0}
            material = make_material(asset_id, look, self.textures)
            # Models normally have their origin at the base, so the stand-in does too.
            link(
                make_primitive(
                    f"{asset_id} fallback", fallback["shape"], fallback["size"], material, True
                ),
                collection,
            )
        else:
            for obj in import_gltf(path):
                for user in obj.users_collection:
                    user.objects.unlink(obj)
                link(obj, collection)
        self.collections[asset_id] = collection
        return collection

    def make(self, name, asset_id):
        obj = bpy.data.objects.new(name, None)
        obj.instance_type = "COLLECTION"
        obj.instance_collection = self._collection(asset_id)
        return obj


# --- world, lights, camera ---------------------------------------------------------------


def add_world(spec, assets, files):
    world = bpy.data.worlds.new("world")
    bpy.context.scene.world = world
    tree = with_nodes(world)
    background = find_node(tree, "BACKGROUND")
    strength = spec["strength"]

    path = files.get(spec["asset"]) if spec["type"] == "hdri" else None
    if spec["type"] == "hdri" and path is None:
        spec = assets[spec["asset"]]["fallback"]

    if spec["type"] == "hdri":
        # At rotation 0 the middle of the image faces +X, as in Three.js.
        coords = tree.nodes.new("ShaderNodeTexCoord")
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.inputs["Rotation"].default_value = (0, 0, math.radians(spec["rotation_deg"]))
        env = tree.nodes.new("ShaderNodeTexEnvironment")
        env.image = load_image(path, data=False)
        tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
        tree.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
        tree.links.new(env.outputs["Color"], background.inputs["Color"])
    elif spec["type"] == "sky":
        sky = tree.nodes.new("ShaderNodeTexSky")
        kinds = {i.identifier for i in sky.bl_rna.properties["sky_type"].enum_items}
        sky.sky_type = next(k for k in SKY_SCALE if k in kinds)
        sky.sun_disc = False  # direct sunlight comes from a sun light
        sky.sun_elevation = math.radians(spec["sun_elevation_deg"])
        sky.sun_rotation = math.radians(spec["sun_azimuth_deg"])
        tree.links.new(sky.outputs["Color"], background.inputs["Color"])
        strength *= SKY_SCALE[sky.sky_type]
    else:
        background.inputs["Color"].default_value = (*rm.hex_to_linear(spec["color"]), 1.0)
    background.inputs["Strength"].default_value = strength


def light_color(spec):
    if "temperature_k" in spec:
        return rm.kelvin_to_linear(spec["temperature_k"])
    return rm.hex_to_linear(spec.get("color", "#ffffff"))


def add_light(spec):
    kind = spec["type"]
    data = bpy.data.lights.new(spec["id"], kind.upper())
    data.color = light_color(spec)
    obj = bpy.data.objects.new(spec["id"], data)
    if kind == "sun":
        data.energy = spec["irradiance_w_m2"]
        data.angle = math.radians(spec["angular_size_deg"])
        towards = rm.direction_to_sun(spec["elevation_deg"], spec["azimuth_deg"])
        place_aimed(obj, towards, rm.look_at_matrix(towards, (0.0, 0.0, 0.0)))
        return link(obj)
    data.energy = spec["power_w"]
    if kind == "area":
        data.shape = "RECTANGLE"
        data.size, data.size_y = spec["width_m"], spec["height_m"]
    else:
        data.shadow_soft_size = spec["radius_m"]
    if kind == "spot":
        data.spot_size = math.radians(spec["cone_deg"])
        data.spot_blend = spec["softness"]
    position = spec["position"]
    straight_down = (position[0], position[1] - 1, position[2])  # any aim suits a point light
    aim = rm.look_at_matrix(position, spec.get("look_at", straight_down))
    place_aimed(obj, position, aim)
    obj.visible_camera = False  # seen in reflections, not as a floating shape in the shot
    return link(obj)


def add_camera(spec):
    data = bpy.data.cameras.new("camera")
    obj = link(bpy.data.objects.new("camera", data))
    bpy.context.scene.camera = obj
    key = spec["path"][0]
    data.sensor_fit = spec["sensor_fit"].upper()
    if data.sensor_fit == "VERTICAL":
        data.sensor_height = spec["sensor_mm"]
    else:  # with AUTO, Blender applies the width to the longer image side
        data.sensor_width = spec["sensor_mm"]
    data.lens = key.get("lens_mm", spec["lens_mm"])
    data.clip_start, data.clip_end = spec["clip_near_m"], spec["clip_far_m"]
    if "look_at" in key:
        rotation = rm.look_at_matrix(key["position"], key["look_at"], key.get("roll_deg", 0.0))
    else:
        rotation = rm.euler_matrix(key["rotation_deg"])
    place_aimed(obj, key["position"], rotation)
    if spec["f_stop"] is not None:
        focus = key.get("focus_distance_m", spec.get("focus_distance_m"))
        if focus is None:
            focus = math.dist(key["position"], key["look_at"])
        data.dof.use_dof = True
        data.dof.aperture_fstop = spec["f_stop"]
        data.dof.focus_distance = focus
    return obj


# --- entry point -------------------------------------------------------------------------


def build(params):
    scene, files = params["scene"], params["files"]
    assets = {a["id"]: a for a in scene["assets"]}
    textures = Textures(assets, files)
    models = Models(assets, files, textures)

    # The glTF goes first, while no other object can take one of its names.
    nodes = {}
    if params["gltf"]:
        import_gltf(params["gltf"]["path"])
        nodes = params["gltf"]["nodes"]
    add_world(scene["world"], assets, files)
    for light in scene["lights"]:
        add_light(light)
    objects = {}
    for spec in scene["objects"]:
        if spec["type"] == "model":
            obj = models.make(spec["id"], spec["asset"])
        else:
            material = make_material(spec["id"], spec["material"], textures)
            obj = make_primitive(spec["id"], spec["shape"], spec["size"], material)
        place(obj, spec["position"], spec["rotation_deg"], spec["scale"])
        objects[spec["id"]] = link(obj)
    for track in scene["motion"]:
        if "object" in track:
            target = objects[track["object"]]
        else:
            target = bpy.data.objects.get(nodes[track["node"]])
            if target is None:
                raise RuntimeError(
                    f"glTF node {track['node']!r} cannot be moved: it is part of a skeleton"
                )
        place(target, **rm.first_values(track["keyframes"], ("position", "rotation_deg", "scale")))
    add_camera(scene["camera"])
