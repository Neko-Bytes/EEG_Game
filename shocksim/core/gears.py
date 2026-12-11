"""Automatic gearbox selector: Reverse, Neutral, Drive, changed with the wheel's paddles.

Right paddle shifts up (R -> N -> D), left paddle down (D -> N -> R), like a sequential
selector. A shift only happens below max_shift_speed_kmh, so nobody drops into reverse at
speed. Pure Python: the car (sim/ego.py) turns the gear into CARLA's reverse flag.
"""

from __future__ import annotations

from dataclasses import dataclass

REVERSE = "R"
NEUTRAL = "N"
DRIVE = "D"
ORDER = (REVERSE, NEUTRAL, DRIVE)


@dataclass
class GearBox:
    gear: str
    max_shift_speed_kmh: float
    refused: int = 0  # shifts asked for while too fast (shown as a hint)

    def __post_init__(self) -> None:
        if self.gear not in ORDER:
            raise ValueError(f"gear must be one of {ORDER}, got {self.gear!r}")

    def shift(self, direction: int, speed_kmh: float) -> bool:
        """direction +1 (up, towards D) or -1 (down, towards R). True if the gear changed."""
        i = ORDER.index(self.gear) + direction
        if not 0 <= i < len(ORDER):
            return False
        if speed_kmh > self.max_shift_speed_kmh:
            self.refused += 1
            return False
        self.gear = ORDER[i]
        return True


@dataclass(frozen=True)
class DriveCommand:
    throttle: float
    brake: float
    reverse: bool


def drive_command(gear: str, throttle: float, brake: float) -> DriveCommand:
    """What reaches the wheels: in N the engine is not connected (no throttle), in R the
    throttle drives backwards. Brakes work in every gear."""
    if gear == NEUTRAL:
        return DriveCommand(0.0, brake, False)
    return DriveCommand(throttle, brake, gear == REVERSE)
