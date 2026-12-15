"""Do not block the box (see core/junction_rules.py for the logic).

CARLA's Traffic Manager lets a car drive into a junction when its light is green even if
the lane behind the junction is full, so the car then sits in the junction until the
queue ahead moves. JunctionClearer watches the cars about to enter a junction and holds
(speed 0 through the TM) any car whose exit lane has no room, until there is room or
box_max_hold_s has passed.

Positions come from the world snapshot (no per-car server call); the exit lanes of a
junction never change, so they are worked out once per junction entrance.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from ..config import TrafficConfig
from ..core.junction_rules import HoldBook, Point, can_stop_before, pocket_blocked

log = logging.getLogger(__name__)
STEP_M = 2.0


class JunctionClearer:
    def __init__(self, world: Any, town: Any, tm: Any, cfg: TrafficConfig) -> None:
        self._world = world
        self._town = town
        self._tm = tm
        self._cfg = cfg
        self._book = HoldBook(cfg.box_max_hold_s, cfg.box_cooldown_s)
        self._pockets: dict[tuple[int, int, int], tuple[float, list[list[Point]]] | None] = {}
        self.holds = 0  # how many holds were started (a run summary number)

    def step(self, car_ids: list[int], now_s: float) -> None:
        cfg = self._cfg
        if cfg.box_look_m <= 0:
            return
        snap = self._world.get_snapshot()
        states = {}
        for cid in car_ids:
            s = snap.find(cid)
            if s is None:
                continue
            tf, v = s.get_transform(), s.get_velocity()
            states[cid] = (tf.location, math.hypot(v.x, v.y))
        cars = [(loc.x, loc.y, sp) for loc, sp in states.values()]
        for cid, (loc, speed) in states.items():
            held_before = cid in self._book.held()
            wp = self._town.get_waypoint(loc)
            if wp.is_junction:
                self._release(cid)
                continue
            found = self._junction_ahead(wp, cfg.box_look_m)
            if found is None:
                self._release(cid)
                continue
            dist_m, pockets = found
            # a car that cannot stop any more is left alone; so is one that waits already
            can_stop = can_stop_before(dist_m, speed, cfg.box_brake_mps2, cfg.box_margin_m)
            others = [c for c in cars if (c[0], c[1]) != (loc.x, loc.y)]
            blocked = bool(pockets) and any(
                pocket_blocked(p, others, cfg.box_radius_m, cfg.box_slow_mps) for p in pockets
            )
            hold = self._book.update(cid, blocked and (can_stop or held_before), now_s)
            if hold and not held_before:
                self.holds += 1
                self._set_speed(cid, 100.0)
            elif held_before and not hold:
                self._set_speed(cid, cfg.speed_difference_pct)

    def _release(self, cid: int) -> None:
        if self._book.release(cid):
            self._set_speed(cid, self._cfg.speed_difference_pct)

    def _set_speed(self, cid: int, pct: float) -> None:
        actor = self._world.get_actor(cid)
        if actor is not None:
            self._tm.vehicle_percentage_speed_difference(actor, pct)

    def _junction_ahead(self, wp: Any, look_m: float) -> tuple[float, list[list[Point]]] | None:
        """(distance to the junction, exit pockets) for the junction within look_m ahead."""
        d = STEP_M
        cur = wp
        while d <= look_m:
            nxt = cur.next(STEP_M)
            if not nxt:
                return None
            cur = nxt[0]
            if cur.is_junction:
                key = (cur.road_id, cur.lane_id, int(cur.s / STEP_M))
                if key not in self._pockets:
                    self._pockets[key] = self._work_out(cur)
                known = self._pockets[key]
                return None if known is None else (d, known[1])
            d += STEP_M
        return None

    def _work_out(self, mouth: Any) -> tuple[float, list[list[Point]]] | None:
        """Exit lanes of the junction entered at `mouth`: for each exit a list of points
        along the lane for box_pocket_m after the junction."""
        frontier = [mouth]
        exits: list[Any] = []
        for _ in range(60):  # up to 120 m of junction
            nxt: list[Any] = []
            for w in frontier:
                for n in w.next(STEP_M):
                    (nxt if n.is_junction else exits).append(n)
            if not nxt:
                break
            frontier = nxt
        pockets: list[list[Point]] = []
        for e in exits:
            pts: list[Point] = []
            cur = e
            walked = 0.0
            while walked <= self._cfg.box_pocket_m:
                loc = cur.transform.location
                pts.append((loc.x, loc.y))
                nxt = cur.next(STEP_M)
                if not nxt:
                    break
                cur = nxt[0]
                walked += STEP_M
            pockets.append(pts)
        return (0.0, pockets) if pockets else None
