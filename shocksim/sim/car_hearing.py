"""Where the cars around the driver are, for the sound of traffic (core/traffic_mix.py).

One world snapshot per refresh (a single call, not one per car); only cars within hearing
range are returned.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from ..core.traffic_mix import Source


class NearbyCars:
    def __init__(
        self, world: Any, ego: Any, car_ids: Callable[[], list[int]], hear_m: float
    ) -> None:
        self._world = world
        self._ego = ego
        self._car_ids = car_ids
        self._hear_m = hear_m

    def sources(self) -> list[Source]:
        snapshot = self._world.get_snapshot()
        me = snapshot.find(self._ego.id)
        if me is None:
            return []
        t = me.get_transform()
        yaw = math.radians(t.rotation.yaw)
        out: list[Source] = []
        for car_id in self._car_ids():
            snap = snapshot.find(car_id)
            if snap is None:
                continue
            loc = snap.get_transform().location
            dx, dy = loc.x - t.location.x, loc.y - t.location.y
            dist = math.hypot(dx, dy)
            if dist >= self._hear_m:
                continue
            bearing = math.degrees(math.atan2(dy, dx) - yaw)  # CARLA: +y is to the right
            bearing = (bearing + 180.0) % 360.0 - 180.0
            v = snap.get_velocity()
            out.append(Source(dist, bearing, math.sqrt(v.x**2 + v.y**2 + v.z**2)))
        return out
