"""Green-biased traffic lights: which light matters to the driver and what it should show.

CARLA's lights run on fixed timers and ignore the driver, so a drive is full of red lights.
Here the lights the driver is about to reach are decided once, in advance and reproducibly
(same seed = same lights), as mostly green, now and then red. A red one is held until the
driver has stopped and waited a moment, so a red light is always a real, short red light
and never one that flips to green while the driver is still far away.

Pure Python (no CARLA): sim/signals.py reads the lights and applies the commands.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum

from ..config import SignalConfig


class Show(Enum):
    GREEN = "green"
    RED = "red"


@dataclass(frozen=True)
class StopPoint:
    """Where a light's stop line is and which way the cars it controls drive (CARLA yaw)."""

    x: float
    y: float
    yaw_deg: float


def angle_diff_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def distance_ahead_m(
    x: float, y: float, yaw_deg: float, stop: StopPoint, cfg: SignalConfig
) -> float | None:
    """Metres from the driver to the stop line along the driver's heading, or None if this
    light does not control the driver's lane (other direction, other street, far to the side).
    Negative = the driver has already passed the line."""
    if angle_diff_deg(yaw_deg, stop.yaw_deg) > cfg.heading_tolerance_deg:
        return None
    rad = math.radians(yaw_deg)
    dx, dy = stop.x - x, stop.y - y
    ahead = dx * math.cos(rad) + dy * math.sin(rad)
    sideways = -dx * math.sin(rad) + dy * math.cos(rad)
    if abs(sideways) > cfg.lateral_tolerance_m:
        return None
    return ahead


class SignalPlan:
    """Decides, light group by light group, whether the driver meets green or red.

    Reproducible: the answer depends only on the seed and on how many lights the driver
    has met so far. Red never comes twice within `min_greens_between_reds` lights.
    """

    def __init__(self, cfg: SignalConfig) -> None:
        self._cfg = cfg
        self._rng = random.Random(cfg.seed)
        self._greens_since_red = cfg.min_greens_between_reds  # a red may come at once

    def next_is_green(self) -> bool:
        cfg = self._cfg
        if self._greens_since_red < cfg.min_greens_between_reds:
            green = True
        else:
            green = self._rng.random() >= cfg.red_probability
        self._greens_since_red = self._greens_since_red + 1 if green else 0
        return green


@dataclass(frozen=True)
class Command:
    show: Show
    release: bool  # True: the driver is through, give the light back to its normal cycle


class ManagedLight:
    """One light group the driver is approaching, from the moment it is picked until the
    driver is through. update() says what the driver's light must show."""

    def __init__(self, cfg: SignalConfig, green: bool, now_s: float) -> None:
        self._cfg = cfg
        self.green = green
        self._started_s = now_s
        self._waiting_since_s: float | None = None
        self._red_over = green

    def update(self, now_s: float, ahead_m: float, speed_mps: float) -> Command:
        cfg = self._cfg
        if ahead_m < -cfg.release_behind_m:
            return Command(Show.GREEN, release=True)
        if self._red_over:
            return Command(Show.GREEN, release=False)
        # red: ends once the driver has waited near the line for red_hold_s, or after
        # red_max_s at the latest (so a slow driver is never held up for long)
        near_and_slow = 0 <= ahead_m <= cfg.stop_zone_m and speed_mps <= cfg.stopped_speed_mps
        if near_and_slow:
            if self._waiting_since_s is None:
                self._waiting_since_s = now_s
            if now_s - self._waiting_since_s >= cfg.red_hold_s:
                self._red_over = True
        else:
            self._waiting_since_s = None
        if now_s - self._started_s >= cfg.red_max_s or ahead_m < 0:
            self._red_over = True  # driver ran it, or took too long: let go
        return Command(Show.GREEN if self._red_over else Show.RED, release=False)
