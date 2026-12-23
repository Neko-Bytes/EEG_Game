"""Intelligent Driver Model (Treiber et al.): how a car speeds up, keeps its distance and
brakes. The same model many racing and open-world games use for their ambient traffic.

acceleration = a * (1 - (v / v0)^4 - (s_wanted / gap)^2)
s_wanted     = s0 + v * T + v * (v - v_leader) / (2 * sqrt(a * b))

v0 wanted speed, s0 minimum gap at standstill, T time gap, a max acceleration,
b comfortable braking. Pure Python, no CARLA.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

DELTA = 4.0  # exponent of the free-road term (the model's standard value)
MIN_GAP_M = 0.1  # avoids dividing by zero when cars touch
MAX_BRAKE_MPS2 = 9.0  # braking is never harder than this, whatever the formula says


@dataclass(frozen=True)
class IdmParams:
    min_gap_m: float  # s0
    time_gap_s: float  # T
    max_accel_mps2: float  # a
    comfort_brake_mps2: float  # b


def acceleration(
    p: IdmParams, speed_mps: float, wanted_mps: float, gap_m: float | None, leader_mps: float
) -> float:
    """gap_m: bumper-to-bumper distance to the car (or stop line) ahead; None = free road."""
    free = 1.0 - (max(speed_mps, 0.0) / max(wanted_mps, 0.1)) ** DELTA
    # Too fast for the limit alone never needs more than comfortable braking.
    free = max(free, -p.comfort_brake_mps2 / p.max_accel_mps2)
    if gap_m is None:
        return p.max_accel_mps2 * free
    gap = max(gap_m, MIN_GAP_M)
    closing = speed_mps - leader_mps
    wanted_gap = p.min_gap_m + max(
        0.0,
        speed_mps * p.time_gap_s
        + speed_mps * closing / (2.0 * math.sqrt(p.max_accel_mps2 * p.comfort_brake_mps2)),
    )
    # Above the wanted speed the two reasons to brake are not added up: the stronger one counts.
    near = (wanted_gap / gap) ** 2
    acc = p.max_accel_mps2 * (free - near if free > 0 else min(free, 1.0 - near))
    return max(acc, -MAX_BRAKE_MPS2)
