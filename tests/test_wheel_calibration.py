"""Steering/pedal mapping, calibration helpers and the YAML writer (no wheel or CARLA needed)."""

from dataclasses import replace

import pytest

from shocksim.config import load_config, set_yaml_values
from shocksim.core.typed import ConfigError
from shocksim.devices.mapping import (
    largest_change,
    pedal_curve,
    steer_fraction,
    wheel_input,
)


def test_steer_fraction_reaches_full_lock_with_offset_centre():
    # centre slightly off zero, stops not symmetric: each side still maps to exactly -1 / 1
    assert steer_fraction(0.05, 0.05, -0.98, 0.97) == 0.0
    assert steer_fraction(-0.98, 0.05, -0.98, 0.97) == pytest.approx(-1.0)
    assert steer_fraction(0.97, 0.05, -0.98, 0.97) == pytest.approx(1.0)
    assert steer_fraction(0.51, 0.05, -0.98, 0.97) == pytest.approx(0.5)
    assert steer_fraction(2.0, 0.05, -0.98, 0.97) == 1.0  # clamped


def test_steer_fraction_inverted_axis():
    # a wheel whose axis grows to the left
    assert steer_fraction(1.0, 0.0, 1.0, -1.0) == pytest.approx(-1.0)
    assert steer_fraction(-0.5, 0.0, 1.0, -1.0) == pytest.approx(0.5)


def test_pedal_curve():
    assert pedal_curve(0.5, 1.0) == pytest.approx(0.5)
    assert pedal_curve(0.25, 0.5) == pytest.approx(0.5)  # gamma < 1: stronger early
    assert pedal_curve(1.5, 2.0) == 1.0


def test_largest_change_skips_excluded_axes():
    up = [0.0, 1.0, 1.0, 1.0]
    down = [0.9, -1.0, 1.0, 1.0]
    assert largest_change(up, down) == 1  # axis 1 moved 2.0
    assert largest_change(up, down, exclude=(1,)) == 0


def test_wheel_input_uses_per_pedal_calibration():
    c = replace(
        load_config().session.controls,
        brake_released_value=1.0,
        brake_pressed_value=-0.1,  # a firm press on the stiff brake = 100%
        brake_gamma=1.0,
        steer_center_value=0.0,
        steer_deadzone=0.0,
    )
    axes = {c.steer_axis: 0.0, c.throttle_axis: 1.0, c.brake_axis: -0.1}
    m = wheel_input(lambda i: axes.get(i, 1.0), c)
    assert (m.steer, m.throttle, m.brake) == (0.0, 0.0, pytest.approx(1.0))


def test_set_yaml_values_keeps_comments_and_other_sections():
    text = (
        "controls:\n"
        "  steer_axis: 0        # comment stays\n"
        "  brake_axis: 3\n"
        "ego:\n"
        "  brake_axis: 9\n"
    )
    out = set_yaml_values(text, "controls", {"steer_axis": 2, "brake_axis": -0.25})
    assert out == (
        "controls:\n"
        "  steer_axis: 2        # comment stays\n"
        "  brake_axis: -0.25\n"
        "ego:\n"
        "  brake_axis: 9\n"
    )


def test_set_yaml_values_refuses_unknown_keys():
    with pytest.raises(ConfigError):
        set_yaml_values("controls:\n  a: 1\n", "controls", {"b": 2})
    with pytest.raises(ConfigError):
        set_yaml_values("controls:\n  a: 1\n", "nope", {"a": 2})


def test_flat_steering_curve():
    from shocksim.sim.ego import flat_steering_curve

    assert flat_steering_curve([(0, 1.0), (60, 0.8), (120, 0.7)]) == [
        (0, 1.0),
        (60, 1.0),
        (120, 1.0),
    ]
    assert flat_steering_curve([]) == [(0.0, 1.0)]


def test_pedals_read_released_until_they_first_move():
    from shocksim.config import load_config
    from shocksim.devices.mapping import UntouchedPedals

    c = load_config().session.controls
    raw = {c.steer_axis: 0.0, c.throttle_axis: 0.0, c.brake_axis: 0.0}
    axis = UntouchedPedals(raw.__getitem__, c)
    assert axis(c.throttle_axis) == c.throttle_released_value  # SDL's 0.0 before any event
    assert axis(c.steer_axis) == 0.0  # steering centre is a real value
    raw[c.throttle_axis] = 0.9
    assert axis(c.throttle_axis) == 0.9
    raw[c.throttle_axis] = 0.0
    assert axis(c.throttle_axis) == 0.0  # once moved, 0.0 is half pressed
    assert axis(c.brake_axis) == c.brake_released_value


def test_brake_reaches_full_before_the_stiff_end_of_the_pedal():
    from shocksim.config import brake_full_at, brake_strength_pct
    from shocksim.devices.mapping import brake_reach

    assert brake_reach(0.36, 0.72) == pytest.approx(0.5)
    assert brake_reach(0.72, 0.72) == 1.0 and brake_reach(0.95, 0.72) == 1.0
    assert brake_full_at(0) == 1.0 and brake_full_at(100) == pytest.approx(0.3)
    for pct in (0, 25, 40, 100):
        assert brake_strength_pct(brake_full_at(pct)) == pct
    c = replace(
        load_config().session.controls,
        brake_released_value=1.0,
        brake_pressed_value=-1.0,
        brake_gamma=1.0,
        pedal_deadzone=0.0,
        brake_full_at=0.5,
    )
    half_travel = {c.brake_axis: 0.0, c.throttle_axis: c.throttle_released_value}
    assert wheel_input(lambda i: half_travel.get(i, 0.0), c).brake == pytest.approx(1.0)
