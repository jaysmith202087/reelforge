# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Vertices, faces and UVs of the primitive shapes, in plain Python (no ``bpy``).

Scene axes (Y up), centred on the origin, ``size`` is the full width, height and depth. UVs
follow the matching Three.js geometries, so a texture sits the same way in the preview and in
the render. Vertices are shared across UV seams, which keeps smooth shading seamless.
"""

import math
from collections import namedtuple

SEGMENTS = 96  # around spheres, cylinders and cones; enough for a smooth outline at 1080p
RINGS = 48

# verts: [(x, y, z)]; faces: [(vertex, ...)] counter-clockwise from outside;
# uvs: one [(u, v), ...] per face; smooth: one bool per face
Shape = namedtuple("Shape", "verts faces uvs smooth")

_QUAD_UV = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


def _plane():
    verts = [(-0.5, 0.0, 0.5), (0.5, 0.0, 0.5), (0.5, 0.0, -0.5), (-0.5, 0.0, -0.5)]
    return Shape(verts, [(0, 1, 2, 3)], [_QUAD_UV], [False])


def _cube():
    verts = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]
    # Each face starts at its lower left corner as seen from outside.
    faces = [
        (5, 4, 6, 7),  # +X
        (0, 1, 3, 2),  # -X
        (3, 7, 6, 2),  # +Y
        (0, 4, 5, 1),  # -Y
        (1, 5, 7, 3),  # +Z
        (4, 0, 2, 6),  # -Z
    ]
    return Shape(verts, faces, [_QUAD_UV] * 6, [False] * 6)


def _sphere():
    verts = [(0.0, 0.5, 0.0)]
    for r in range(1, RINGS):
        theta = math.pi * r / RINGS
        for s in range(SEGMENTS):
            phi = 2 * math.pi * s / SEGMENTS
            verts.append(
                (
                    -0.5 * math.cos(phi) * math.sin(theta),
                    0.5 * math.cos(theta),
                    0.5 * math.sin(phi) * math.sin(theta),
                )
            )
    verts.append((0.0, -0.5, 0.0))
    south = len(verts) - 1
    faces, uvs = [], []
    for r in range(RINGS):
        top, bottom = 1 - r / RINGS, 1 - (r + 1) / RINGS
        for s in range(SEGMENTS):
            nxt = (s + 1) % SEGMENTS
            u0, u1 = s / SEGMENTS, (s + 1) / SEGMENTS
            upper, lower = 1 + (r - 1) * SEGMENTS, 1 + r * SEGMENTS
            if r == 0:
                faces.append((0, lower + s, lower + nxt))
                uvs.append([((u0 + u1) / 2, top), (u0, bottom), (u1, bottom)])
            elif r == RINGS - 1:
                faces.append((upper + s, south, upper + nxt))
                uvs.append([(u0, top), ((u0 + u1) / 2, bottom), (u1, top)])
            else:
                faces.append((upper + s, lower + s, lower + nxt, upper + nxt))
                uvs.append([(u0, top), (u0, bottom), (u1, bottom), (u1, top)])
    return Shape(verts, faces, uvs, [True] * len(faces))


def _circle(y):
    angles = [2 * math.pi * s / SEGMENTS for s in range(SEGMENTS)]
    verts = [(0.5 * math.sin(a), y, 0.5 * math.cos(a)) for a in angles]
    side = 1 if y > 0 else -1
    uv = [(0.5 + 0.5 * math.cos(a), 0.5 + 0.5 * side * math.sin(a)) for a in angles]
    return verts, uv


def _cylinder():
    top, top_uv = _circle(0.5)
    bottom, bottom_uv = _circle(-0.5)
    n = SEGMENTS
    faces = [(n + s, n + (s + 1) % n, (s + 1) % n, s) for s in range(n)]
    uvs = [[(s / n, 0.0), ((s + 1) / n, 0.0), ((s + 1) / n, 1.0), (s / n, 1.0)] for s in range(n)]
    faces += [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    uvs += [top_uv, bottom_uv[::-1]]
    return Shape(top + bottom, faces, uvs, [True] * n + [False] * 2)


def _cone():
    base, base_uv = _circle(-0.5)
    n = SEGMENTS
    # One tip vertex per side: a shared one would get a normal pointing straight up.
    verts = base + [(0.0, 0.5, 0.0)] * n
    faces = [(s, (s + 1) % n, n + s) for s in range(n)]
    uvs = [[(s / n, 0.0), ((s + 1) / n, 0.0), ((s + 0.5) / n, 1.0)] for s in range(n)]
    faces.append(tuple(reversed(range(n))))
    uvs.append(base_uv[::-1])
    return Shape(verts, faces, uvs, [True] * n + [False])


SHAPES = {
    "plane": _plane,
    "cube": _cube,
    "sphere": _sphere,
    "cylinder": _cylinder,
    "cone": _cone,
}


def shape(name, size):
    """Build shape ``name`` with full ``size`` (width, height, depth) in metres."""
    unit = SHAPES[name]()
    return unit._replace(
        verts=[tuple(c * s for c, s in zip(v, size, strict=True)) for v in unit.verts]
    )
