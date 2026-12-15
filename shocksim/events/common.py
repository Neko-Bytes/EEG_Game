"""Helpers the accident events share. Uses carla only inside functions (rule 2)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any


class EventSkip(Exception):
    """The event cannot be set up here (no free lane, no room...): it is skipped, logged."""


@dataclass
class Env:
    """What an event may touch in the world. Set by the event system before arm()."""

    world: Any
    town: Any
    ego: Any  # the driver's carla.Vehicle
    actors: Any  # ActorRegistry
    rng: random.Random


EXCLUDED = ("ambulance", "firetruck", "dodgecop", "carlacola", "fuso", "sprinter")


def ego_speed_mps(env: Env) -> float:
    v = env.ego.get_velocity()
    return math.hypot(v.x, v.y)


def ahead_distance(env: Env, loc: Any) -> float:
    """Metres from the driver to loc along the driver's heading (negative = behind)."""
    tf = env.ego.get_transform()
    yaw = math.radians(tf.rotation.yaw)
    return (loc.x - tf.location.x) * math.cos(yaw) + (loc.y - tf.location.y) * math.sin(yaw)


def distance_to_ego(env: Env, loc: Any) -> float:
    e = env.ego.get_location()
    return math.hypot(loc.x - e.x, loc.y - e.y)


def waypoint_ahead(env: Env, metres: float) -> Any:
    wp = env.town.get_waypoint(env.ego.get_location())
    nxt = wp.next(metres)
    if not nxt or nxt[0].is_junction:
        raise EventSkip("junction or road end ahead")
    return nxt[0]


def spawn_car(env: Env, wp: Any, speed_mps: float, bikes: bool = False) -> Any:
    """A car (or a bicycle) on waypoint `wp`, already moving at speed_mps along the lane."""
    import carla

    library = env.world.get_blueprint_library()
    pool = sorted(
        (
            b
            for b in library.filter("vehicle.*")
            if (int(b.get_attribute("number_of_wheels")) == 2) == bikes
            and not any(x in b.id for x in EXCLUDED)
            and not (bikes and "vespa" in b.id)
        ),
        key=lambda b: b.id,
    )
    if bikes:
        pool = [b for b in pool if b.id.startswith(("vehicle.bh.", "vehicle.diamondback."))]
    bp = env.rng.choice(pool)
    bp.set_attribute("role_name", "event")
    if bp.has_attribute("color"):
        bp.set_attribute("color", env.rng.choice(bp.get_attribute("color").recommended_values))
    tf = wp.transform
    tf.location.z += 0.4
    actor = env.world.try_spawn_actor(bp, tf)
    if actor is None:
        raise EventSkip("no room to place the vehicle")
    env.actors.add(actor)
    fwd = tf.get_forward_vector()
    actor.set_target_velocity(carla.Vector3D(fwd.x * speed_mps, fwd.y * speed_mps, 0.0))
    return actor


def side_lane(wp: Any, same_direction: bool) -> Any:
    """The nearest driving lane beside `wp` going the same way (or the opposite way)."""
    import carla

    for getter in ("get_left_lane", "get_right_lane"):
        lane = getattr(wp, getter)()
        for _ in range(4):
            if lane is None:
                break
            if (
                lane.lane_type == carla.LaneType.Driving
                and ((lane.lane_id > 0) == (wp.lane_id > 0)) == same_direction
            ):
                return lane
            lane = getattr(lane, getter)()
    raise EventSkip("no " + ("neighbouring" if same_direction else "oncoming") + " lane here")


class PathDriver:
    """Drives a vehicle along its lane (or another lane, or a bit to the side) at a speed.
    Pure pursuit: aim at the lane point a little ahead, steer towards it, hold speed with
    throttle and brake. One apply_control per step()."""

    def __init__(self, vehicle: Any, town: Any) -> None:
        self.vehicle = vehicle
        self.town = town
        self.lane_id: int | None = None  # None = stay in the lane it is in

    def target_wp(self) -> Any:
        wp = self.town.get_waypoint(self.vehicle.get_location())
        if self.lane_id is not None:
            for _ in range(4):
                if wp.lane_id == self.lane_id:
                    break
                wp = wp.get_left_lane() if self._lane_is_left(wp) else wp.get_right_lane()
                if wp is None:
                    break
        return wp

    def _lane_is_left(self, wp: Any) -> bool:
        assert self.lane_id is not None
        # OpenDRIVE: lane ids grow to the left within one direction of travel
        return (self.lane_id > wp.lane_id) if wp.lane_id < 0 else (self.lane_id < wp.lane_id)

    def step(self, target_speed: float, lateral_m: float = 0.0, brake: float | None = None) -> None:
        import carla

        v = self.vehicle.get_velocity()
        speed = math.hypot(v.x, v.y)
        tf = self.vehicle.get_transform()
        wp = self.target_wp()
        if wp is None:
            wp = self.town.get_waypoint(tf.location)
        nxt = wp.next(max(6.0, speed * 0.9))
        aim = (nxt[0] if nxt else wp).transform
        right = aim.get_right_vector()
        x = aim.location.x - right.x * lateral_m
        y = aim.location.y - right.y * lateral_m
        yaw = math.radians(tf.rotation.yaw)
        dx, dy = x - tf.location.x, y - tf.location.y
        angle = math.atan2(
            -dx * math.sin(yaw) + dy * math.cos(yaw), dx * math.cos(yaw) + dy * math.sin(yaw)
        )
        steer = max(-1.0, min(1.0, angle / math.radians(40.0)))
        err = target_speed - speed
        throttle = max(0.0, min(1.0, err * 0.5))
        brk = max(0.0, min(1.0, -err * 0.4)) if brake is None else brake
        if brake is not None:
            throttle = 0.0
        self.vehicle.apply_control(carla.VehicleControl(throttle=throttle, steer=steer, brake=brk))


def road_is_clear(town: Any, loc: Any, ahead_m: float, max_bend_deg: float) -> bool:
    """Not in a junction, none within ahead_m, and no sharp bend: a fair place for a hazard."""
    wp = town.get_waypoint(loc)
    if wp.is_junction:
        return False
    d = 20.0
    last = wp
    while d <= ahead_m:
        nxt = wp.next(d)
        if not nxt or nxt[0].is_junction:
            return False
        last = nxt[0]
        d += 20.0
    bend = abs((last.transform.rotation.yaw - wp.transform.rotation.yaw + 180.0) % 360.0 - 180.0)
    return bend <= max_bend_deg
