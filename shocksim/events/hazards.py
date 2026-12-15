"""The accident events of free drive (catalogue and rules: docs/EVENTS.md).

Every event is placed on the road ahead of the driver when it is armed, waits for a
time-to-collision trigger, starts suddenly (ONSET), is avoidable by a driver who reacts in
about a second, and removes everything it made when it ends. Numbers: config/events.yaml.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from ..core.context import LoopContext
from .base import BaseParams, ShockEvent
from .common import (
    EventSkip,
    PathDriver,
    ahead_distance,
    distance_to_ego,
    ego_speed_mps,
    side_lane,
    spawn_car,
    waypoint_ahead,
)
from .registry import register


def _gap_info(ev: ShockEvent[Any], loc: Any) -> dict[str, Any]:
    speed = ego_speed_mps(ev.env)
    gap = ahead_distance(ev.env, loc)
    return {"ego_kmh": round(speed * 3.6), "gap_m": round(gap, 1)}


# ---- lead_brake -------------------------------------------------------------------------


@dataclass(frozen=True)
class LeadBrakeParams(BaseParams):
    headway_s: float  # the lead car starts this many seconds ahead of the driver
    min_gap_m: float
    settle_s: float  # it drives along like traffic this long before braking
    brake: float  # 0-1
    leave_speed_mps: float  # after stopping it drives off at this speed
    gone_m: float  # the event ends when the lead car is this far away


@register("lead_brake")
class LeadBrake(ShockEvent[LeadBrakeParams]):
    Params = LeadBrakeParams

    def on_arm(self, ctx: LoopContext) -> None:
        env = self.env
        speed = ego_speed_mps(env)
        gap = max(self.params.min_gap_m, self.params.headway_s * speed)
        self.lead = self.track(spawn_car(env, waypoint_ahead(env, gap), speed))
        self.driver = PathDriver(self.lead, env.town)
        self.cruise = speed
        self.braking = False
        self.stopped_for = 0.0

    def should_trigger(self, ctx: LoopContext) -> bool:
        self.driver.step(self.cruise)
        return ctx.clock.sim_time_s - self.armed_at_s >= self.params.settle_s

    def on_onset(self, ctx: LoopContext) -> None:
        self.braking = True

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.lead.get_location())

    def on_update(self, ctx: LoopContext) -> bool:
        v = self.lead.get_velocity()
        speed = math.hypot(v.x, v.y)
        if self.braking:
            self.driver.step(0.0, brake=self.params.brake)
            self.stopped_for = self.stopped_for + ctx.dt_s if speed < 0.5 else 0.0
            if self.stopped_for > 2.0:
                self.braking = False
        else:
            self.driver.step(self.params.leave_speed_mps)
        return distance_to_ego(self.env, self.lead.get_location()) > self.params.gone_m


# ---- ped_dash ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PedDashParams(BaseParams):
    headway_s: float  # the person waits this many seconds ahead of the driver
    min_dist_m: float
    kerb_offset_m: float  # distance from the lane edge
    trigger_ttc_s: float  # runs out when the driver would reach them in this time
    run_speed_mps: float
    run_s: float


@register("ped_dash")
class PedDash(ShockEvent[PedDashParams]):
    Params = PedDashParams

    def on_arm(self, ctx: LoopContext) -> None:
        import carla

        env = self.env
        dist = max(self.params.min_dist_m, self.params.headway_s * ego_speed_mps(env))
        wp = waypoint_ahead(env, dist)
        right = wp.transform.get_right_vector()
        off = wp.lane_width / 2 + self.params.kerb_offset_m
        loc = wp.transform.location
        spot = carla.Location(loc.x + right.x * off, loc.y + right.y * off, loc.z + 1.0)
        library = env.world.get_blueprint_library()
        bp = env.rng.choice(sorted(library.filter("walker.pedestrian.*"), key=lambda b: b.id))
        if bp.has_attribute("is_invincible"):
            bp.set_attribute("is_invincible", "false")
        walker = env.world.try_spawn_actor(bp, carla.Transform(spot, wp.transform.rotation))
        if walker is None:
            raise EventSkip("no room for the person at the kerb")
        env.actors.add(walker)
        self.walker = self.track(walker)
        self.direction = carla.Vector3D(-right.x, -right.y, 0.0)  # across the road
        self.run_left_s = self.params.run_s

    def should_trigger(self, ctx: LoopContext) -> bool:
        gap = ahead_distance(self.env, self.walker.get_location())
        return gap <= ego_speed_mps(self.env) * self.params.trigger_ttc_s

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.walker.get_location())

    def on_update(self, ctx: LoopContext) -> bool:
        import carla

        self.walker.apply_control(
            carla.WalkerControl(direction=self.direction, speed=self.params.run_speed_mps)
        )
        self.run_left_s -= ctx.dt_s
        return self.run_left_s <= 0


# ---- debris -----------------------------------------------------------------------------


@dataclass(frozen=True)
class DebrisParams(BaseParams):
    ttc_s: float  # appears this many seconds ahead of the driver
    min_dist_m: float
    pieces: int  # how many objects
    spacing_m: float
    blueprints: list[str]
    passed_m: float  # the event ends when the driver is this far past it


@register("debris")
class Debris(ShockEvent[DebrisParams]):
    Params = DebrisParams
    first_loc: Any = None

    def should_trigger(self, ctx: LoopContext) -> bool:
        return True  # appears at once: what makes it sudden is the short time to reach it

    def on_onset(self, ctx: LoopContext) -> None:
        import carla

        env = self.env
        dist = max(self.params.min_dist_m, self.params.ttc_s * ego_speed_mps(env))
        library = env.world.get_blueprint_library()
        for i in range(self.params.pieces):
            wp = waypoint_ahead(env, dist + i * self.params.spacing_m)
            bp = library.find(env.rng.choice(self.params.blueprints))
            tf = wp.transform
            tf.location.z += 0.15
            tf.rotation = carla.Rotation(yaw=env.rng.uniform(0, 360))
            prop = env.world.try_spawn_actor(bp, tf)
            if prop is not None:
                env.actors.add(prop)
                self.track(prop)
                self.first_loc = self.first_loc or tf.location  # a new actor reads (0,0,0)
        if not self._actors:
            raise EventSkip("no room for debris")

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.first_loc) | {"pieces": len(self._actors)}

    def on_update(self, ctx: LoopContext) -> bool:
        return ahead_distance(self.env, self._actors[-1].get_location()) < -self.params.passed_m


# ---- cut_in -----------------------------------------------------------------------------


@dataclass(frozen=True)
class CutInParams(BaseParams):
    start_gap_m: float  # the car starts this far ahead, in the next lane
    speed_factor: float  # slower than the driver, so the driver closes in
    trigger_gap_m: float  # it pulls over when the driver is this close
    after_factor: float  # speed after cutting in
    gone_m: float


@register("cut_in")
class CutIn(ShockEvent[CutInParams]):
    Params = CutInParams

    def on_arm(self, ctx: LoopContext) -> None:
        env = self.env
        speed = ego_speed_mps(env)
        ego_wp = env.town.get_waypoint(env.ego.get_location())
        lane = side_lane(ego_wp, same_direction=True)
        nxt = lane.next(self.params.start_gap_m)
        if not nxt or nxt[0].is_junction:
            raise EventSkip("junction ahead in the next lane")
        self.speed = speed * self.params.speed_factor
        self.ego_lane_id = ego_wp.lane_id
        self.car = self.track(spawn_car(env, nxt[0], self.speed))
        self.driver = PathDriver(self.car, env.town)
        self.cut = False

    def should_trigger(self, ctx: LoopContext) -> bool:
        self.driver.step(self.speed)
        gap = ahead_distance(self.env, self.car.get_location())
        return gap <= self.params.trigger_gap_m

    def on_onset(self, ctx: LoopContext) -> None:
        self.driver.lane_id = self.ego_lane_id
        self.cut = True

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.car.get_location())

    def on_update(self, ctx: LoopContext) -> bool:
        self.driver.step(max(self.speed, ego_speed_mps(self.env)) * self.params.after_factor)
        return distance_to_ego(self.env, self.car.get_location()) > self.params.gone_m


# ---- oncoming_drift ---------------------------------------------------------------------


@dataclass(frozen=True)
class OncomingDriftParams(BaseParams):
    headway_s: float  # the oncoming car starts this many seconds ahead (closing speed)
    min_dist_m: float
    speed_mps: float
    trigger_ttc_s: float
    drift_s: float  # time it spends over the centre line
    gone_m: float
    passed_m: float  # ends when it is this far behind the driver


@register("oncoming_drift")
class OncomingDrift(ShockEvent[OncomingDriftParams]):
    Params = OncomingDriftParams

    def on_arm(self, ctx: LoopContext) -> None:
        env = self.env
        closing = ego_speed_mps(env) + self.params.speed_mps
        ego_wp = env.town.get_waypoint(env.ego.get_location())
        lane = side_lane(ego_wp, same_direction=False)
        dist = max(self.params.min_dist_m, self.params.headway_s * closing)
        nxt = lane.previous(dist)  # the oncoming lane runs the other way: "ahead" is previous
        if not nxt or nxt[0].is_junction:
            raise EventSkip("junction ahead in the oncoming lane")
        self.own_lane_id = lane.lane_id
        self.ego_lane_id = ego_wp.lane_id
        self.car = self.track(spawn_car(env, nxt[0], self.params.speed_mps))
        self.driver = PathDriver(self.car, env.town)
        self.drift_left_s = self.params.drift_s

    def should_trigger(self, ctx: LoopContext) -> bool:
        self.driver.step(self.params.speed_mps)
        closing = ego_speed_mps(self.env) + self.params.speed_mps
        return (
            ahead_distance(self.env, self.car.get_location()) <= closing * self.params.trigger_ttc_s
        )

    def on_onset(self, ctx: LoopContext) -> None:
        self.driver.lane_id = self.ego_lane_id

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.car.get_location())

    def on_update(self, ctx: LoopContext) -> bool:
        self.drift_left_s -= ctx.dt_s
        if self.drift_left_s <= 0:
            self.driver.lane_id = self.own_lane_id  # back to its own lane
        self.driver.step(self.params.speed_mps)
        return distance_to_ego(self.env, self.car.get_location()) > self.params.gone_m or (
            ahead_distance(self.env, self.car.get_location()) < -self.params.passed_m
        )


# ---- cyclist_swerve ---------------------------------------------------------------------


@dataclass(frozen=True)
class CyclistSwerveParams(BaseParams):
    headway_s: float
    min_dist_m: float
    speed_mps: float
    edge_offset_m: float  # rides this far to the right of the lane centre
    swerve_m: float  # swerves this far to the left (into the lane)
    trigger_ttc_s: float
    swerve_s: float  # how long it stays out before returning
    passed_m: float


@register("cyclist_swerve")
class CyclistSwerve(ShockEvent[CyclistSwerveParams]):
    Params = CyclistSwerveParams

    def on_arm(self, ctx: LoopContext) -> None:
        env = self.env
        dist = max(self.params.min_dist_m, self.params.headway_s * ego_speed_mps(env))
        self.bike = self.track(
            spawn_car(env, waypoint_ahead(env, dist), self.params.speed_mps, bikes=True)
        )
        self.driver = PathDriver(self.bike, env.town)
        self.lateral = -self.params.edge_offset_m
        self.out_left_s = self.params.swerve_s

    def should_trigger(self, ctx: LoopContext) -> bool:
        self.driver.step(self.params.speed_mps, self.lateral)
        gap = ahead_distance(self.env, self.bike.get_location())
        return gap <= (ego_speed_mps(self.env) - self.params.speed_mps) * self.params.trigger_ttc_s

    def on_onset(self, ctx: LoopContext) -> None:
        self.lateral = self.params.swerve_m

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        return _gap_info(self, self.bike.get_location())

    def on_update(self, ctx: LoopContext) -> bool:
        self.out_left_s -= ctx.dt_s
        if self.out_left_s <= 0:
            self.lateral = -self.params.edge_offset_m
        self.driver.step(self.params.speed_mps, self.lateral)
        return ahead_distance(self.env, self.bike.get_location()) < -self.params.passed_m
