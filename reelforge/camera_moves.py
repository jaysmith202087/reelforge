# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Camera paths for basic moves: dolly, pan and orbit.

Each function returns keyframes for ``camera.path`` in a scene file. They use only ``position``
and ``look_at``, so both renderers play them without knowing about moves. Keyframes join with
straight lines, so a pan or orbit is written as many short steps along its arc. Moves start and
stop softly unless ``ease`` is off.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

Keyframe = dict[str, Any]

ARC_STEP_DEG = 3.0  # leaves the arc by 0.03 % of its radius at most


def _check(position: Sequence[float], look_at: Sequence[float], duration_s: float) -> None:
    if not (duration_s > 0 and math.isfinite(duration_s)):
        raise ValueError("duration_s must be more than 0")
    if math.dist(position, look_at) < 1e-6:
        raise ValueError("look_at must be a different point from position")


def _ease(u: float) -> float:
    return u * u * (3 - 2 * u)


def dolly(
    position: Sequence[float],
    look_at: Sequence[float],
    distance_m: float,
    duration_s: float,
    *,
    ease: bool = True,
) -> list[Keyframe]:
    """Move along the line of sight: towards ``look_at``, or away with a negative distance."""
    _check(position, look_at, duration_s)
    reach = math.dist(position, look_at)
    if not distance_m < reach:
        raise ValueError(f"distance_m must be less than the {reach:g} m to look_at")
    u = distance_m / reach
    end = [p + (q - p) * u for p, q in zip(position, look_at, strict=True)]
    interpolation = "ease" if ease else "linear"
    return [
        {"t": 0, "position": list(position), "look_at": list(look_at),
         "interpolation": interpolation},
        {"t": duration_s, "position": end, "look_at": list(look_at)},
    ]  # fmt: skip


def _turn(point: Sequence[float], centre: Sequence[float], degrees: float) -> list[float]:
    """Turn ``point`` about the vertical line through ``centre``, clockwise seen from above."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    x, z = point[0] - centre[0], point[2] - centre[2]
    return [centre[0] + c * x - s * z, point[1], centre[2] + s * x + c * z]


def _arc(degrees: float, duration_s: float, ease: bool) -> list[tuple[float, float]]:
    """``(time, angle)`` steps, evenly spaced in time and at most ARC_STEP_DEG apart."""
    if not math.isfinite(degrees) or abs(degrees) > 36000:
        raise ValueError("degrees must be between -36000 and 36000")
    fastest = 1.5 if ease else 1.0  # an eased move peaks at 1.5 times its average speed
    steps = max(1, math.ceil(abs(degrees) * fastest / ARC_STEP_DEG))
    us = [n / steps for n in range(steps + 1)]
    return [(u * duration_s, degrees * (_ease(u) if ease else u)) for u in us]


def pan(
    position: Sequence[float],
    look_at: Sequence[float],
    degrees: float,
    duration_s: float,
    *,
    ease: bool = True,
) -> list[Keyframe]:
    """Turn the camera on the spot, to the right for positive ``degrees``."""
    _check(position, look_at, duration_s)
    return [
        {"t": t, "position": list(position), "look_at": _turn(look_at, position, angle),
         "interpolation": "linear"}
        for t, angle in _arc(degrees, duration_s, ease)
    ]  # fmt: skip


def orbit(
    position: Sequence[float],
    look_at: Sequence[float],
    degrees: float,
    duration_s: float,
    *,
    ease: bool = True,
) -> list[Keyframe]:
    """Circle ``look_at`` at a fixed height, clockwise seen from above for positive ``degrees``."""
    _check(position, look_at, duration_s)
    return [
        {"t": t, "position": _turn(position, look_at, angle), "look_at": list(look_at),
         "interpolation": "linear"}
        for t, angle in _arc(degrees, duration_s, ease)
    ]  # fmt: skip
