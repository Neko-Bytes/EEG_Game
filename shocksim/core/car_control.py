"""Steering and pedals for a real (full physics) traffic car.

The driver model (core/lanes.py) says how hard to accelerate; this turns that and the lane's
centre line into throttle, brake and steering. Steering is "pure pursuit": aim at a point on
the lane some metres ahead, further ahead when faster, like a human looks down the road.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .lane_graph import Path, Pose


@dataclass(frozen=True)
class ControlParams:
    """config: traffic_model"""

    aim_min_m: float
    aim_time_s: float  # aim this many seconds ahead
    throttle_per_mps2: float
    brake_per_mps2: float
    speed_gain_per_s: float  # corrects the error between wanted and real speed
    max_steer_change_per_s: float  # of full lock, so wheels never snap
    hold_brake: float  # brake pedal while standing


@dataclass(frozen=True)
class Pedals:
    throttle: float
    brake: float
    steer: float  # -1 (left) .. 1 (right), CARLA's convention


def aim_point(paths: Sequence[Path], s_m: float) -> Pose:
    """The place s metres along a chain of lanes."""
    for path in paths[:-1]:
        if s_m <= path.length_m:
            return path.pose(s_m)
        s_m -= path.length_m
    return paths[-1].pose(s_m)


class CarController:
    def __init__(self, params: ControlParams, wheelbase_m: float, max_steer_deg: float) -> None:
        self._p = params
        self._wheelbase_m = wheelbase_m
        self._max_steer_rad = math.radians(max_steer_deg)
        self._steer = 0.0
        self._target_mps: float | None = None

    def update(
        self,
        rear_axle: Pose,
        speed_mps: float,
        accel_mps2: float,
        paths: Sequence[Path],
        rear_s_m: float,
        dt_s: float,
    ) -> Pedals:
        """paths: the car's lane and the ones it will take; rear_s_m: the rear axle's place on
        the first of them (may be negative just after a lane change-over)."""
        p = self._p
        aim_m = p.aim_min_m + p.aim_time_s * speed_mps
        aim = aim_point(paths, rear_s_m + aim_m)
        dx, dy = aim.x - rear_axle.x, aim.y - rear_axle.y
        yaw = math.radians(rear_axle.yaw_deg)
        sideways = -dx * math.sin(yaw) + dy * math.cos(yaw)
        dist2 = max(dx * dx + dy * dy, 1.0)
        wheel = math.atan(self._wheelbase_m * 2.0 * sideways / dist2)
        wanted = min(1.0, max(-1.0, wheel / self._max_steer_rad))
        step = p.max_steer_change_per_s * dt_s
        self._steer += min(step, max(-step, wanted - self._steer))

        # The model's acceleration, summed up, is the speed the car should have by now.
        if self._target_mps is None or abs(self._target_mps - speed_mps) > 2.0:
            self._target_mps = speed_mps
        self._target_mps = max(0.0, self._target_mps + accel_mps2 * dt_s)
        push = accel_mps2 + p.speed_gain_per_s * (self._target_mps - speed_mps)
        if self._target_mps < 0.1 and speed_mps < 0.5 and accel_mps2 <= 0.05:
            return Pedals(0.0, p.hold_brake, self._steer)
        if push >= 0:
            return Pedals(min(1.0, push * p.throttle_per_mps2), 0.0, self._steer)
        return Pedals(0.0, min(1.0, -push * p.brake_per_mps2), self._steer)
