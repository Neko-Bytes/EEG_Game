"""Pure maths for turning raw wheel/pedal axes into driving controls. No pygame here."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ControlInput:
    """Driver input for one frame. steer: -1 (left) .. 1 (right); pedals: 0 .. 1."""

    steer: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0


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
