# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Pure-Python parts of the scene builder: axes, aiming, colours and primitive shapes."""

import math

import numpy as np
import pytest

from reelforge.blender_scripts import rf_math as rm
from reelforge.blender_scripts import rf_shapes

SHAPES = sorted(rf_shapes.SHAPES)


def test_axes_conversion_is_a_rotation():
    m = np.array(rm.TO_BLENDER)
    assert np.allclose(m @ m.T, np.eye(3)) and np.isclose(np.linalg.det(m), 1)
    assert rm.to_blender((1, 2, 3)) == tuple(m @ (1, 2, 3)) == (1, -3, 2)


def test_euler_order_is_rx_ry_rz():
    assert np.allclose(np.array(rm.euler_matrix((0, 90, 0))) @ (0, 0, -1), (-1, 0, 0))
    assert np.allclose(np.array(rm.euler_matrix((90, 0, 0))) @ (0, 1, 0), (0, 0, 1))
    # Rz acts first, then Rx: +X goes to +Y and then to +Z.
    assert np.allclose(np.array(rm.euler_matrix((90, 0, 90))) @ (1, 0, 0), (0, 0, 1))


@pytest.mark.parametrize(
    ("position", "target", "up"),
    [
        ((0, 1, 5), (0, 1, 0), (0, 1, 0)),
        ((3, 9, -2), (-1, 0, 4), None),
        ((0, 5, 0), (0, 0, 0), (0, 0, -1)),  # straight down: -Z is up
        ((2, 0, 2), (2, 7, 2), (0, 0, -1)),  # straight up
    ],
)
def test_look_at(position, target, up):
    m = np.array(rm.look_at_matrix(position, target))
    assert np.allclose(m @ m.T, np.eye(3)) and np.isclose(np.linalg.det(m), 1)
    forward = np.subtract(target, position) / math.dist(target, position)
    assert np.allclose(m @ (0, 0, -1), forward)
    if up:
        assert np.allclose(m @ (0, 1, 0), up)
    else:
        assert np.isclose((m @ (1, 0, 0))[1], 0)  # horizon stays level


def test_roll_matches_rotation_deg_z():
    rolled = rm.look_at_matrix((0, 0, 5), (0, 0, 0), roll_deg=30)
    assert np.allclose(rolled, rm.euler_matrix((0, 0, 30)))


def test_direction_to_sun():
    assert np.allclose(rm.direction_to_sun(0, 0), (0, 0, -1))
    assert np.allclose(rm.direction_to_sun(0, 90), (1, 0, 0))
    assert np.allclose(rm.direction_to_sun(90, 200), (0, 1, 0))


def test_first_values_come_from_the_first_keyframe_that_sets_a_channel():
    keys = [{"t": 0, "position": [1, 0, 0]}, {"t": 1, "position": [2, 0, 0], "scale": [3, 3, 3]}]
    values = rm.first_values(keys, ("position", "rotation_deg", "scale"))
    assert values == {"position": [1, 0, 0], "scale": [3, 3, 3]}


def test_hex_colours():
    assert rm.hex_to_linear("#ffffff") == (1, 1, 1)
    assert rm.hex_to_linear("#808080")[0] == pytest.approx(0.21586, abs=1e-4)
    assert rm.hex_to_linear("#0a0000")[0] == pytest.approx(10 / 255 / 12.92)
    assert rm.hex_to_rgb("#33ff00") == pytest.approx((0.2, 1, 0))


def test_kelvin_colours():
    for kelvin in (1000, 1900, 3000, 6500, 20000):
        r, g, b = rm.kelvin_to_linear(kelvin)
        assert min(r, g, b) >= 0
        assert 0.2126 * r + 0.7152 * g + 0.0722 * b == pytest.approx(1)
    # Close to the white of sRGB at 6500 K, and chromaticity of a 2856 K bulb (illuminant A).
    assert rm.kelvin_to_linear(6500) == pytest.approx((1, 1, 1), abs=0.06)
    to_xyz = np.linalg.inv(
        [
            [3.2404542, -1.5371385, -0.4985314],
            [-0.9692660, 1.8760108, 0.0415560],
            [0.0556434, -0.2040259, 1.0572252],
        ]
    )
    xyz = to_xyz @ rm.kelvin_to_linear(2856)
    assert xyz[:2] / xyz.sum() == pytest.approx((0.4476, 0.4074), abs=0.004)
    ratios = [r / max(b, 1e-9) for r, _, b in map(rm.kelvin_to_linear, (2000, 4000, 8000, 16000))]
    assert ratios == sorted(ratios, reverse=True)


def triangles(shape):
    """Fan triangles as (corner positions, corner UVs)."""
    for face, uvs in zip(shape.faces, shape.uvs, strict=True):
        for i in range(1, len(face) - 1):
            pick = (0, i, i + 1)
            yield (
                np.array([shape.verts[face[k]] for k in pick]),
                np.array([uvs[k] for k in pick]),
            )


@pytest.mark.parametrize("name", SHAPES)
def test_shape_size_and_layout(name):
    shape = rf_shapes.shape(name, (2, 3, 4))
    verts = np.array(shape.verts)
    height = 0 if name == "plane" else 1.5
    assert np.allclose(verts.max(axis=0), (1, height, 2), atol=0.01)
    assert np.allclose(verts.min(axis=0), (-1, -height, -2), atol=0.01)
    assert len(shape.faces) == len(shape.uvs) == len(shape.smooth)
    used = set()
    for face, uvs in zip(shape.faces, shape.uvs, strict=True):
        assert len(face) == len(uvs) == len(set(face))
        used |= set(face)
    assert used == set(range(len(verts)))
    flat = np.array([uv for face in shape.uvs for uv in face])
    assert flat.min() >= 0 and flat.max() <= 1


@pytest.mark.parametrize("name", SHAPES)
def test_shape_faces_point_outwards_and_uvs_are_not_mirrored(name):
    for corners, uvs in triangles(rf_shapes.shape(name, (1, 1, 1))):
        normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
        if name == "plane":
            assert normal[1] > 0
        else:
            assert normal @ corners.mean(axis=0) > 0
        a, b = uvs[1] - uvs[0], uvs[2] - uvs[0]
        assert a[0] * b[1] - a[1] * b[0] > 0


def test_volumes():
    def volume(name):
        shape = rf_shapes.shape(name, (2, 2, 2))
        return sum(np.linalg.det(c) for c, _ in triangles(shape)) / 6

    assert volume("cube") == pytest.approx(8)
    assert volume("sphere") == pytest.approx(4 / 3 * math.pi, rel=0.01)
    assert volume("cylinder") == pytest.approx(2 * math.pi, rel=0.01)
    assert volume("cone") == pytest.approx(2 / 3 * math.pi, rel=0.01)


def test_uvs_follow_three_js():
    def uv_at(name, point):
        shape = rf_shapes.shape(name, (1, 1, 1))
        return {
            (round(u, 6), round(v, 6))
            for face, uvs in zip(shape.faces, shape.uvs, strict=True)
            for i, (u, v) in zip(face, uvs, strict=True)
            if np.allclose(shape.verts[i], point)
        }

    assert uv_at("plane", (-0.5, 0, 0.5)) == {(0, 0)}
    assert uv_at("plane", (0.5, 0, -0.5)) == {(1, 1)}
    # Values read from THREE.SphereGeometry and THREE.CylinderGeometry.
    assert uv_at("sphere", (-0.5, 0, 0)) == {(0, 0.5), (1, 0.5)}
    assert uv_at("sphere", (0, 0, 0.5)) == {(0.25, 0.5)}
    assert uv_at("cylinder", (0, 0.5, 0.5)) == {(0, 1), (1, 1), (1, 0.5)}
    assert uv_at("cylinder", (0.5, -0.5, 0)) == {(0.25, 0), (0.5, 0)}
