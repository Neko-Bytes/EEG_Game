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
from ..core.stop_reason import NORMAL, stop_reason

log = logging.getLogger(__name__)
STEP_M = 2.0
BUCKET_M = 4.0
MAX_DRIVE_MPS = 70.0  # faster than this between two looks means the car was moved


class DrivenSpeed:
    """Speed from the distance driven between calls. Snapshot velocity is 0 for cars beyond
    the hybrid-physics radius (they are moved without physics), so it cannot be trusted."""

    def __init__(self) -> None:
        self._last: dict[int, tuple[float, float, float]] = {}

    def update(self, cid: int, x: float, y: float, now_s: float) -> float:
        lx, ly, lt = self._last.get(cid, (x, y, now_s))
        self._last[cid] = (x, y, now_s)
        dt = now_s - lt
        return math.hypot(x - lx, y - ly) / dt if dt > 0.05 else 0.0


class JunctionClearer:
    def __init__(
        self,
        world: Any,
        town: Any,
        tm: Any,
        cfg: TrafficConfig,
        driver: dict[int, tuple[float, float]] | None = None,
    ) -> None:
        self._driver = driver or {}  # car -> its own speed % (restored after a hold)
        self._world = world
        self._town = town
        self._tm = tm
        self._cfg = cfg
        self._book = HoldBook(cfg.box_max_hold_s, cfg.box_cooldown_s)
        self._speeds = DrivenSpeed()
        self._pockets: dict[tuple[int, int, int], tuple[float, list[list[Point]]] | None] = {}
        self._ahead: dict[tuple[int, int, int], tuple[float, list[list[Point]]] | None] = {}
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
            loc = s.get_transform().location
            states[cid] = (loc, self._speeds.update(cid, loc.x, loc.y, now_s))
        cars = [(loc.x, loc.y, sp) for loc, sp in states.values()]
        for cid, (loc, speed) in states.items():
            held_before = cid in self._book.held()
            wp = self._town.get_waypoint(loc)
            if wp.is_junction:
                self._release(cid)
                continue
            found = self._junction_cached(wp, cfg.box_look_m)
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
                self._set_speed(cid, self._own_speed(cid))

    def held_ids(self) -> list[int]:
        return self._book.held()

    def _release(self, cid: int) -> None:
        if self._book.release(cid):
            self._set_speed(cid, self._own_speed(cid))

    def _own_speed(self, cid: int) -> float:
        return self._driver.get(cid, (self._cfg.speed_difference_pct, 0.0))[0]

    def _set_speed(self, cid: int, pct: float) -> None:
        actor = self._world.get_actor(cid)
        if actor is not None:
            self._tm.vehicle_percentage_speed_difference(actor, pct)

    def _junction_cached(self, wp: Any, look_m: float) -> tuple[float, list[list[Point]]] | None:
        """_junction_ahead, remembered per lane and 4 m of road: the answer never changes,
        and the Traffic Manager shares the map in this process, so many waypoint calls from
        here slowed CARLA (Town12: 98% -> 88% of frames at 29+, 2026-12-15). The distance
        is made 4 m shorter (a car in the bucket may be that much closer): safe side."""
        key = (wp.road_id, wp.lane_id, int(wp.s / BUCKET_M))
        if key not in self._ahead:
            found = self._junction_ahead(wp, look_m)
            self._ahead[key] = None if found is None else (max(0.0, found[0] - BUCKET_M), found[1])
        return self._ahead[key]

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


class StopAudit:
    """Finds abrupt stops near the driver and says why (core/stop_reason.py). A stop is a car
    going from audit_from_mps to a standstill within audit_within_s. Positions come from
    the world snapshot; the reason is worked out (a few server calls) only for the stop."""

    def __init__(self, world: Any, town: Any, cfg: TrafficConfig) -> None:
        self._world = world
        self._town = town
        self._cfg = cfg
        self._peak: dict[int, tuple[float, float]] = {}  # car -> (peak speed, time of it)
        self._speeds = DrivenSpeed()
        self.counts: dict[str, int] = {}

    def step(
        self,
        car_ids: list[int],
        walker_ids: list[int],
        driver_id: int,
        now_s: float,
        held: list[int],
    ) -> None:
        cfg = self._cfg
        snap = self._world.get_snapshot()
        me = snap.find(driver_id)
        if me is None:
            return
        mp = me.get_transform().location
        pos: dict[int, tuple[float, float, float, float]] = {}  # x, y, yaw_rad, speed
        for cid in car_ids:
            s = snap.find(cid)
            if s is None:
                continue
            tf = s.get_transform()
            x, y = tf.location.x, tf.location.y
            # speed from the distance driven: cars beyond the hybrid-physics radius are
            # moved without physics and report velocity 0 (2026-12-15), which looked like stops
            speed = self._speeds.update(cid, x, y, now_s)
            if speed > MAX_DRIVE_MPS:  # moved by the traffic keeper, not driven
                speed = 0.0
                self._peak.pop(cid, None)
            pos[cid] = (x, y, math.radians(tf.rotation.yaw), speed)
        for cid, (x, y, yaw, speed) in pos.items():
            peak_speed, peak_t = self._peak.get(cid, (0.0, now_s))
            if speed >= peak_speed or now_s - peak_t > cfg.audit_within_s:
                self._peak[cid] = (speed, now_s)
                continue
            if speed > 0.5 or peak_speed < cfg.audit_from_mps:
                continue
            self._peak[cid] = (0.0, now_s)  # reported once per stop
            near = math.hypot(x - mp.x, y - mp.y)
            if near > cfg.audit_range_m:
                continue
            self._report(cid, x, y, yaw, peak_speed, near, pos, walker_ids, snap, held)

    def _report(
        self,
        cid: int,
        x: float,
        y: float,
        yaw: float,
        from_mps: float,
        near_m: float,
        pos: dict[int, tuple[float, float, float, float]],
        walker_ids: list[int],
        snap: Any,
        held: list[int],
    ) -> None:
        import carla

        cfg = self._cfg
        wp = self._town.get_waypoint(carla.Location(x, y, 0.0))
        lights = self._world.get_traffic_lights_from_waypoint(wp, cfg.box_look_m or 30.0)
        states = [str(t.state).lower() for t in lights]
        light = next((s for s in ("red", "yellow") if s in states), "green" if states else "")
        gap = -1.0
        for oid, (ox, oy, _, _) in pos.items():
            dx, dy = ox - x, oy - y
            ahead = dx * math.cos(yaw) + dy * math.sin(yaw)
            side = abs(-dx * math.sin(yaw) + dy * math.cos(yaw))
            if oid != cid and ahead > 0 and side < 2.5 and (gap < 0 or ahead < gap):
                gap = ahead
        walker = -1.0
        for wid in walker_ids:
            w = snap.find(wid)
            if w is not None:
                loc = w.get_transform().location
                d = math.hypot(loc.x - x, loc.y - y)
                if walker < 0 or d < walker:
                    walker = d
        why = stop_reason(
            bool(wp.is_junction),
            light,
            gap,
            walker,
            cid in held,
            cfg.audit_queue_gap_m,
            cfg.audit_walker_m,
        )
        self.counts[why] = self.counts.get(why, 0) + 1
        if why not in NORMAL:
            log.info(
                "audit: car %d stopped from %.0f km/h at (%.0f, %.0f), %.0f m from the driver: "
                "%s (light %s, car ahead %.0f m, person %.0f m, road %d lane %d)",
                cid,
                from_mps * 3.6,
                x,
                y,
                near_m,
                why,
                light or "none",
                gap,
                walker,
                wp.road_id,
                wp.lane_id,
            )
