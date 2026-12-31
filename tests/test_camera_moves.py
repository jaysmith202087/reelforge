# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jared Smith and ReelForge contributors
"""Camera moves, played back through the same maths the Blender builder uses."""

import math

import numpy as np
import pytest

from reelforge.blender_scripts import rf_math as rm
from reelforge.camera_moves import dolly, orbit, pan
from reelforge.scene_file import normalise, validate

EYE, TARGET = [1, 2, 6], [1, 1, 1]


def player(path):
    scene = {"format": "reelforge-scene", "version": 0, "clip": {"duration_s": 2}}
    scene["camera"] = {"path": path}
    assert validate(scene) == []
    camera = normalise(scene)["camera"]
    return lambda t: rm.camera_state(camera, t)


def forward(state):
    return np.array(state["rotation"]) @ (0, 0, -1)


def heading(state):
    x, _, z = forward(state)
    return math.degrees(math.atan2(x, -z))  # like an azimuth: clockwise from -Z


def test_dolly_in_and_out():
    reach = math.dist(EYE, TARGET)
    for distance in (2, -3):
        at = player(dolly(EYE, TARGET, distance, 2))
        assert math.dist(at(2)["position"], TARGET) == pytest.approx(reach - distance)
        assert math.dist(at(1)["position"], EYE) == pytest.approx(abs(distance) / 2)
        assert np.allclose(forward(at(0)), forward(at(1.3)))
    slow_start = math.dist(player(dolly(EYE, TARGET, 2, 2))(0.2)["position"], EYE)
    steady = math.dist(player(dolly(EYE, TARGET, 2, 2, ease=False))(0.2)["position"], EYE)
    assert steady == pytest.approx(0.2) and slow_start < 0.3 * steady


@pytest.mark.parametrize("degrees", [70, -200, 1])
def test_pan_turns_right_on_the_spot_with_a_level_horizon(degrees):
    at = player(pan(EYE, TARGET, degrees, 2, ease=False))
    tilt = forward(at(0))[1]
    for t in np.linspace(0, 2, 23):
        state = at(t)
        turned = heading(state) - heading(at(0)) - degrees * t / 2
        assert (turned + 180) % 360 - 180 == pytest.approx(0, abs=0.02)
        assert state["position"] == tuple(EYE)
        assert forward(state)[1] == pytest.approx(tilt, abs=1e-3)
        assert np.array(state["rotation"])[1, 0] == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("degrees", [90, -360, 540])
def test_orbit_keeps_its_distance_height_and_target(degrees):
    at = player(orbit(EYE, TARGET, degrees, 2))
    reach = math.dist(EYE, TARGET)
    for t in np.linspace(0, 2, 41):
        position = at(t)["position"]
        assert math.dist(position, TARGET) == pytest.approx(reach, rel=5e-4)
        assert position[1] == EYE[1]
    # Clockwise from above: a camera south of its target (+Z) first moves west (-X).
    assert (at(0.2)["position"][0] < EYE[0]) == (degrees > 0)
    half = math.radians(degrees / 2)
    assert at(1)["position"] == pytest.approx(
        (1 - 5 * math.sin(half), 2, 1 + 5 * math.cos(half)), abs=0.01
    )


def test_moves_refuse_impossible_requests():
    with pytest.raises(ValueError, match="less than the"):
        dolly([0, 0, 5], [0, 0, 0], 5, 2)
    for move in (dolly, pan, orbit):
        with pytest.raises(ValueError, match="duration_s"):
            move(EYE, TARGET, 1, 0)
        with pytest.raises(ValueError, match="different point"):
            move(EYE, EYE, 1, 2)
    with pytest.raises(ValueError, match="degrees"):
        orbit(EYE, TARGET, float("nan"), 2)
