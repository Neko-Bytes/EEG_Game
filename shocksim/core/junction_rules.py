"""Do not block the box: a car must not enter a junction when the lane it will leave by
is full of slow cars (it would sit in the junction until the queue ahead moves on).
Pure logic; the CARLA glue is sim/traffic_rules.py."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

Point = tuple[float, float]
CarState = tuple[float, float, float]  # x, y, speed (m/s)


def pocket_blocked(
    pocket: list[Point], cars: list[CarState], radius_m: float, slow_mps: float
) -> bool:
    """True when a slow or standing car is within radius_m of a point of the exit pocket
    (points along the lane just after the junction)."""
    for x, y, speed in cars:
        if speed >= slow_mps:
            continue
        for px, py in pocket:
            if math.hypot(x - px, y - py) <= radius_m:
                return True
    return False


def can_stop_before(
    distance_m: float, speed_mps: float, brake_mps2: float, margin_m: float
) -> bool:
    """Can a car at speed_mps still stop before a point distance_m ahead?"""
    return distance_m >= speed_mps * speed_mps / (2.0 * brake_mps2) + margin_m


@dataclass
class HoldBook:
    """Which cars are held before a junction. A car is held while its exit is blocked, for
    at most max_hold_s, and then waits cooldown_s before it can be held again (so a
    gridlock always dissolves)."""

    max_hold_s: float
    cooldown_s: float
    _since: dict[int, float] = field(default_factory=dict)
    _free_after: dict[int, float] = field(default_factory=dict)

    def update(self, car: int, blocked: bool, now_s: float) -> bool:
        """Returns True when the car should be held now."""
        since = self._since.get(car)
        if since is not None:
            if blocked and now_s - since < self.max_hold_s:
                return True
            del self._since[car]
            if blocked:
                self._free_after[car] = now_s + self.cooldown_s
            return False
        if blocked and now_s >= self._free_after.get(car, 0.0):
            self._since[car] = now_s
            return True
        return False

    def release(self, car: int) -> bool:
        """The car is past the junction or gone. True if it was held."""
        return self._since.pop(car, None) is not None

    def held(self) -> list[int]:
        return list(self._since)
