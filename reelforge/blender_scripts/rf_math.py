# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Scene-file maths in plain Python: axes, rotations, aiming, keyframes and light colours.

Runs inside Blender next to ``build_scene.py`` and is also imported by the tests, so it must
not import ``bpy`` or anything from ReelForge. Matrices are 3x3, as tuples of rows. The
conventions are the ones in ``docs/scene-format.md`` (Y up).
"""

import bisect
import math

# Scene axes (Y up) to Blender axes (Z up): (x, y, z) -> (x, -z, y). A rotation, so
# handedness and face winding are kept. Blender's glTF importer does the same.
TO_BLENDER = ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))


def to_blender(v):
    """Convert a point or direction from scene axes to Blender axes."""
    return (v[0], -v[2], v[1])


def matmul(a, b):
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)) for r in range(3)
    )


def transpose(m):
    return tuple(zip(*m, strict=True))


def euler_matrix(rotation_deg):
    """``rotation_deg`` [x, y, z] as the matrix Rx * Ry * Rz (Three.js order XYZ)."""
    (cx, sx), (cy, sy), (cz, sz) = (
        (math.cos(math.radians(a)), math.sin(math.radians(a))) for a in rotation_deg
    )
    rx = ((1.0, 0.0, 0.0), (0.0, cx, -sx), (0.0, sx, cx))
    ry = ((cy, 0.0, sy), (0.0, 1.0, 0.0), (-sy, 0.0, cy))
    rz = ((cz, -sz, 0.0), (sz, cz, 0.0), (0.0, 0.0, 1.0))
    return matmul(matmul(rx, ry), rz)


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit(v):
    length = math.hypot(*v)
    return tuple(c / length for c in v)


def look_at_matrix(position, target, roll_deg=0.0):
    """Rotation of a camera or light at ``position`` that looks along -Z at ``target``."""
    back = _unit(tuple(p - t for p, t in zip(position, target, strict=True)))
    right = _cross((0.0, 1.0, 0.0), back)
    if math.hypot(*right) < 1e-6:  # straight up or down
        right = _cross((0.0, 0.0, -1.0), back)
    right = _unit(right)
    up = _cross(back, right)
    return matmul(transpose((right, up, back)), euler_matrix((0.0, 0.0, roll_deg)))


def object_rotation(rotation):
    """Scene-axes rotation of an object whose mesh was converted with :func:`to_blender`."""
    return matmul(matmul(TO_BLENDER, rotation), transpose(TO_BLENDER))


def aim_rotation(rotation):
    """Scene-axes rotation of a camera or light.

    Both programs look along local -Z with +Y up, so only the world side is converted.
    """
    return matmul(TO_BLENDER, rotation)


def direction_to_sun(elevation_deg, azimuth_deg):
    el, az = math.radians(elevation_deg), math.radians(azimuth_deg)
    return (math.sin(az) * math.cos(el), math.sin(el), -math.cos(az) * math.cos(el))


# --- keyframes ---------------------------------------------------------------------------

# A frame this close to a keyframe (seconds) counts as being on it. Frame times are n / fps,
# so without it rounding could make a "hold" jump one frame late.
TIME_EPS = 1e-6


def segment(keyframes, t):
    """``(a, b, u)``: the keyframes around time ``t`` and how far to go from ``a`` to ``b``.

    ``u`` already includes the interpolation. Outside the keyframes the nearest one holds.
    """
    n = bisect.bisect_right(keyframes, t + TIME_EPS, key=lambda k: k["t"])
    if n == 0 or n == len(keyframes):
        key = keyframes[max(0, n - 1)]
        return key, key, 0.0
    a, b = keyframes[n - 1], keyframes[n]
    u = min(1.0, max(0.0, (t - a["t"]) / (b["t"] - a["t"])))
    if a["interpolation"] == "ease":
        u = u * u * (3.0 - 2.0 * u)
    elif a["interpolation"] == "hold":
        u = 0.0
    return a, b, u


def lerp(a, b, u):
    """Mix two numbers or two vectors. Exact at both ends and when they are equal."""
    if isinstance(a, (tuple, list)):
        return tuple(lerp(x, y, u) for x, y in zip(a, b, strict=True))
    return a if a == b else a * (1.0 - u) + b * u


def channel_keyframes(keyframes, channels):
    """For each channel that is set at all, the keyframes that set it."""
    found = {c: [k for k in keyframes if c in k] for c in channels}
    return {c: keys for c, keys in found.items() if keys}


def sample_channels(channels, t):
    """Value of each channel from :func:`channel_keyframes` at time ``t``."""
    out = {}
    for name, keys in channels.items():
        a, b, u = segment(keys, t)
        out[name] = lerp(a[name], b[name], u)
    return out


def camera_state(camera, t):
    """Camera at time ``t``: ``position``, ``rotation`` (matrix), ``lens_mm``, ``focus_m``.

    ``focus_m`` is ``None`` when the file gives neither a focus distance nor a look_at point.
    """
    a, b, u = segment(camera["path"], t)
    position = lerp(a["position"], b["position"], u)
    lens = lerp(a.get("lens_mm", camera["lens_mm"]), b.get("lens_mm", camera["lens_mm"]), u)
    to_target = None
    if "look_at" in a:
        target = lerp(a["look_at"], b["look_at"], u)
        to_target = math.dist(position, target)
        if to_target < 1e-6:
            raise ValueError(f"the camera reaches its look_at point at {t:.3f} s")
        roll = lerp(a.get("roll_deg", 0.0), b.get("roll_deg", 0.0), u)
        rotation = look_at_matrix(position, target, roll)
    else:
        rotation = euler_matrix(lerp(a["rotation_deg"], b["rotation_deg"], u))

    def focus(key):  # a keyframe without its own distance stays on the look_at point
        return key.get("focus_distance_m", camera.get("focus_distance_m", to_target))

    near, far = focus(a), focus(b)
    return {
        "position": position,
        "rotation": rotation,
        "lens_mm": lens,
        "focus_m": None if near is None or far is None else lerp(near, far, u),
    }


# --- colour ------------------------------------------------------------------------------


def hex_to_rgb(color):
    """``#rrggbb`` as three stored values from 0 to 1, without any colour conversion."""
    return tuple(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))


def hex_to_linear(color):
    """sRGB hex colour as linear Rec. 709 RGB."""
    return tuple(
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in hex_to_rgb(color)
    )


def _lobe(x, mean, below, above):
    return math.exp(-0.5 * ((x - mean) / (below if x < mean else above)) ** 2)


def _cie_xyz(nm):
    """CIE 1931 observer, analytic fit from Wyman, Sloan and Shirley (JCGT 2013)."""
    return (
        1.056 * _lobe(nm, 599.8, 37.9, 31.0)
        + 0.362 * _lobe(nm, 442.0, 16.0, 26.7)
        - 0.065 * _lobe(nm, 501.1, 20.4, 26.2),
        0.821 * _lobe(nm, 568.8, 46.9, 40.5) + 0.286 * _lobe(nm, 530.9, 16.3, 31.1),
        1.217 * _lobe(nm, 437.0, 11.8, 36.0) + 0.681 * _lobe(nm, 459.0, 26.0, 13.8),
    )


def kelvin_to_linear(kelvin):
    """Linear Rec. 709 colour of a black body, scaled to luminance 1.

    Constant luminance means changing the temperature changes the tint, not how much light
    there is. Colours outside the gamut (below about 1900 K) are clipped to it.
    """
    x = y = z = 0.0
    for nm in range(380, 781, 5):
        # Planck's law; the constant factor drops out in the scaling below.
        power = nm**-5.0 / math.expm1(1.438777e7 / (nm * kelvin))
        cx, cy, cz = _cie_xyz(nm)
        x, y, z = x + power * cx, y + power * cy, z + power * cz
    rgb = (
        3.2404542 * x - 1.5371385 * y - 0.4985314 * z,
        -0.9692660 * x + 1.8760108 * y + 0.0415560 * z,
        0.0556434 * x - 0.2040259 * y + 1.0572252 * z,
    )
    rgb = tuple(max(0.0, c) for c in rgb)
    luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return tuple(c / luminance for c in rgb)
