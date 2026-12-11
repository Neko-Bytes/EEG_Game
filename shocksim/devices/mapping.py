"""Pure maths for turning raw wheel/pedal axes into driving controls. No pygame here."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..config import ControlsConfig


@dataclass(frozen=True)
class ControlInput:
    """Driver input for one frame. steer: -1 (left) .. 1 (right); pedals: 0 .. 1.

    throttle is the driver's demand as a share of the car's full acceleration; the car
    turns it into CARLA throttle (sim/ego.py, core/response.py)."""

    steer: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    shift: int = 0  # paddle this frame: +1 up (towards D), -1 down (towards R), 0 none


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def pedal_fraction(raw: float, released: float, pressed: float) -> float:
    """Map a raw pedal axis to 0 (up) .. 1 (fully down), whatever direction the axis runs."""
    return clamp((raw - released) / (pressed - released), 0.0, 1.0)


def apply_deadzone(x: float, deadzone: float) -> float:
    """Zero small values around the centre and rescale the rest so full lock stays 1."""
    if abs(x) <= deadzone:
        return 0.0
    sign = 1.0 if x > 0 else -1.0
    return sign * (abs(x) - deadzone) / (1.0 - deadzone)


def step_towards(current: float, target: float, max_step: float) -> float:
    """Move current towards target by at most max_step (smooth keyboard steering)."""
    if abs(target - current) <= max_step:
        return target
    return current + max_step if target > current else current - max_step


def steer_fraction(raw: float, center: float, left: float, right: float) -> float:
    """Map a raw wheel axis to -1 (full left lock) .. 0 (centre) .. 1 (full right lock).

    Each side is scaled on its own, so a wheel whose centre is not exactly 0 still
    reaches exactly -1 and 1 at the physical stops measured by tools/calibrate_wheel.py.
    """
    if (raw - center) * (right - center) >= 0:  # on the right-hand side of centre
        span = right - center
        return clamp((raw - center) / span, 0.0, 1.0) if span else 0.0
    span = left - center
    return -clamp((raw - center) / span, 0.0, 1.0) if span else 0.0


def brake_reach(fraction: float, full_at: float) -> float:
    """Full brake already at `full_at` of the pedal travel, proportional before it."""
    return clamp(fraction / full_at, 0.0, 1.0)


def pedal_curve(fraction: float, gamma: float) -> float:
    """Shape pedal travel 0..1. gamma 1 = linear; below 1 = more effect early in the travel."""
    return clamp(fraction, 0.0, 1.0) ** gamma


def largest_change(before: list[float], after: list[float], exclude: tuple[int, ...] = ()) -> int:
    """Index of the axis that moved most between two snapshots (used by calibration)."""
    candidates = [i for i in range(min(len(before), len(after))) if i not in exclude]
    if not candidates:
        raise ValueError("no axes left to choose from")
    return max(candidates, key=lambda i: abs(after[i] - before[i]))


def wheel_input(get_axis: Callable[[int], float], c: ControlsConfig) -> ControlInput:
    """Turn raw wheel/pedal axes into steer/throttle/brake using the calibrated settings."""
    steer = steer_fraction(
        get_axis(c.steer_axis), c.steer_center_value, c.steer_left_value, c.steer_right_value
    )
    throttle = pedal_fraction(
        get_axis(c.throttle_axis), c.throttle_released_value, c.throttle_pressed_value
    )
    brake = pedal_fraction(get_axis(c.brake_axis), c.brake_released_value, c.brake_pressed_value)
    return ControlInput(
        steer=apply_deadzone(steer, c.steer_deadzone),
        throttle=pedal_curve(apply_deadzone(throttle, c.pedal_deadzone), c.throttle_gamma),
        brake=pedal_curve(
            brake_reach(apply_deadzone(brake, c.pedal_deadzone), c.brake_full_at), c.brake_gamma
        ),
    )


class UntouchedPedals:
    """SDL reports every axis as exactly 0.0 until the device first sends a value, and 0.0
    is a half-pressed pedal on the G923 (found 2026-12-11: the car drove off with nobody
    touching it). Each pedal reads as released until its axis has reported anything else."""

    def __init__(self, get_axis: Callable[[int], float], c: ControlsConfig) -> None:
        self._get_axis = get_axis
        self._released = {
            c.throttle_axis: c.throttle_released_value,
            c.brake_axis: c.brake_released_value,
        }
        self._woken: set[int] = set()

    def __call__(self, axis: int) -> float:
        value = self._get_axis(axis)
        if axis in self._released and axis not in self._woken:
            if value == 0.0:
                return self._released[axis]
            self._woken.add(axis)
        return value
