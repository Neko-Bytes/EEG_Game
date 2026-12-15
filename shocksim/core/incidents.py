"""What counts as an incident, and who caused it. Pure logic, no CARLA.

The sensors (sim/incidents.py) only hand over raw facts; the rules live here so they are
tested without a simulator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import markers

DRIVER = "driver"


def cause(active_event: str) -> str:
    """Who caused it: the shock event under way ("scenario:ped_dash") or the driver."""
    return f"scenario:{active_event}" if active_event else DRIVER


def collision_marker(other_type_id: str) -> str:
    """CARLA blueprint id of what was hit -> marker name."""
    if other_type_id.startswith(
        ("walker.", "vehicle.bh.", "vehicle.diamondback.", "vehicle.gazelle.")
    ):
        return markers.COLLISION_PERSON
    if other_type_id.startswith("vehicle."):
        return markers.COLLISION_VEHICLE
    return markers.COLLISION_OBJECT


@dataclass
class Cooldown:
    """Lets one thing through, then nothing of the same key for `window_s`. With
    `sliding`, every attempt restarts the window: one long contact (a car pushing against
    a barrier) stays one incident however long it lasts."""

    window_s: float
    sliding: bool = False
    _last: dict[object, float] = field(default_factory=dict)

    def ready(self, key: object, now_s: float) -> bool:
        last = self._last.get(key)
        blocked = last is not None and now_s - last < self.window_s
        if self.sliding or not blocked:
            self._last[key] = now_s
        return not blocked


class HardBrakeDetector:
    """Braking harder than `decel_mps2` while faster than `min_kmh`. One report per
    `cooldown_s`, at the frame the threshold is first crossed."""

    def __init__(self, decel_mps2: float, min_kmh: float, cooldown_s: float) -> None:
        self._decel = decel_mps2
        self._min_kmh = min_kmh
        self._cool = Cooldown(cooldown_s)

    def update(self, speed_kmh: float, accel_long_mps2: float, now_s: float) -> bool:
        if speed_kmh < self._min_kmh or -accel_long_mps2 < self._decel:
            return False
        return self._cool.ready("brake", now_s)


class RedLightWatcher:
    """Reports once each time the car goes from outside to inside a junction while the
    light that applies to it is not green. `light_state` is "red"/"yellow"/"green"/""."""

    def __init__(self, cooldown_s: float = 5.0) -> None:
        self._inside = False
        self._cool = Cooldown(cooldown_s)

    def update(self, in_junction: bool, light_state_before: str, now_s: float) -> bool:
        entered = in_junction and not self._inside
        self._inside = in_junction
        return entered and light_state_before == "red" and self._cool.ready("red", now_s)
