"""A small lane network and the cars driving on it (no CARLA).

Lanes are straight-line pieces with a length, a speed limit and successor lanes; cars have a
position along their lane and a speed, and follow the IDM. A lane can be closed at its end
(a red light), which acts like a stopped car at the stop line. sim/ turns lane positions
into CARLA transforms; this module only knows distances.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field

from .idm import IdmParams, acceleration

LOOKAHEAD_LANES = 2  # how many lanes ahead a car looks for a leader or a closed end


@dataclass
class Lane:
    id: int
    length_m: float
    speed_limit_mps: float
    successors: list[int] = field(default_factory=list)
    closed: bool = False  # red light at the end of this lane


@dataclass
class Car:
    id: int
    lane: int
    s_m: float  # distance from the start of its lane to its FRONT bumper
    speed_mps: float
    length_m: float
    route: list[int] = field(default_factory=list)  # lanes chosen to follow, next first


class LaneNetwork:
    def __init__(self, lanes: list[Lane], params: IdmParams, rng: random.Random) -> None:
        self.lanes = {ln.id: ln for ln in lanes}
        self.params = params
        self.rng = rng
        self.cars: dict[int, Car] = {}

    def add(self, car: Car) -> None:
        self.cars[car.id] = car

    def remove(self, car_id: int) -> None:
        self.cars.pop(car_id, None)

    def _next_lane(self, car: Car, lane_id: int) -> int | None:
        """The lane after lane_id for this car: its chosen route, else a random successor
        (chosen once and remembered, so what the car looks at is where it goes)."""
        if lane_id == car.lane and car.route:
            return car.route[0]
        succ = self.lanes[lane_id].successors
        if not succ:
            return None
        if lane_id == car.lane:
            car.route.append(self.rng.choice(succ))
            return car.route[0]
        return succ[0]

    def _by_lane(self) -> dict[int, list[Car]]:
        out: dict[int, list[Car]] = {}
        for c in self.cars.values():
            out.setdefault(c.lane, []).append(c)
        for cars in out.values():
            cars.sort(key=lambda c: c.s_m)
        return out

    def _leader(self, car: Car, by_lane: dict[int, list[Car]]) -> tuple[float | None, float]:
        """(gap in metres, leader speed) for the nearest car or closed lane end ahead."""
        offset = -car.s_m  # distance from the car's front to the start of the lane being looked at
        lane_id: int | None = car.lane
        for step in range(LOOKAHEAD_LANES + 1):
            if lane_id is None:
                return None, 0.0
            lane = self.lanes[lane_id]
            ahead = [
                c
                for c in by_lane.get(lane_id, [])
                if c.id != car.id and (step > 0 or c.s_m > car.s_m)
            ]
            if ahead:
                lead = min(ahead, key=lambda c: c.s_m)
                return offset + lead.s_m - lead.length_m, lead.speed_mps
            if lane.closed:
                return offset + lane.length_m, 0.0
            offset += lane.length_m
            lane_id = self._next_lane(car, lane_id) if step == 0 else self._first_succ(lane_id)
        return None, 0.0

    def _first_succ(self, lane_id: int) -> int | None:
        succ = self.lanes[lane_id].successors
        return succ[0] if succ else None

    def step(self, dt_s: float, on_leave: Callable[[Car], None] | None = None) -> None:
        by_lane = self._by_lane()
        decided = []
        for car in self.cars.values():
            gap, lead_v = self._leader(car, by_lane)
            wanted = self.lanes[car.lane].speed_limit_mps
            decided.append((car, acceleration(self.params, car.speed_mps, wanted, gap, lead_v)))
        for car, acc in decided:  # everyone decides first, then everyone moves
            car.speed_mps = max(0.0, car.speed_mps + acc * dt_s)
            car.s_m += car.speed_mps * dt_s
            lane = self.lanes[car.lane]
            while car.s_m > lane.length_m:
                nxt = self._next_lane(car, car.lane)
                if nxt is None:
                    self.cars.pop(car.id, None)
                    if on_leave:
                        on_leave(car)
                    break
                car.s_m -= lane.length_m
                car.lane = nxt
                car.route.pop(0)
                lane = self.lanes[nxt]
