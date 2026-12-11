"""City life: autopilot cars, cyclists and wandering pedestrians.

    traffic = CityTraffic.spawn(sim, cfg.session.traffic, ego.vehicle)

Cars and bikes are driven by CARLA's Traffic Manager (TM), pedestrians by CARLA's
walker AI (one `controller.ai.walker` per pedestrian). Everything is seeded with
`traffic.seed`, so the same seed gives the same city, and every actor goes into the
ActorRegistry so `carla_session` removes it at the end.

max_spawn_distance_m keeps traffic near the driver; 0 (whole map) suits Town10HD.
On big maps (Town12) a light traffic set is kept around the driver by TrafficBubble,
which moves far-away actors to free spots near the driver (recycle_far_m > 0).

The choice functions at the top are pure Python and unit-tested without CARLA.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..config import TrafficConfig
from .connection import CarlaHandles

log = logging.getLogger(__name__)

BICYCLE = "bicycle"


@dataclass(frozen=True)
class BlueprintInfo:
    """What we need to know about a vehicle blueprint to decide whether to use it."""

    id: str
    base_type: str
    wheels: int


def vehicle_pool(
    blueprints: Sequence[BlueprintInfo], base_types: Sequence[str], exclude: Sequence[str]
) -> list[str]:
    """Blueprint ids for motor traffic: wanted base types, minus excluded name parts."""
    wanted = {t.lower() for t in base_types}
    return sorted(
        b.id
        for b in blueprints
        if b.base_type.lower() in wanted and not any(x in b.id for x in exclude)
    )


def cyclist_pool(blueprints: Sequence[BlueprintInfo]) -> list[str]:
    return sorted(b.id for b in blueprints if b.base_type.lower() == BICYCLE)


def pick_spawn_points(
    points: Sequence[tuple[float, float]],
    ego_xy: tuple[float, float],
    count: int,
    min_distance_m: float,
    max_distance_m: float,
    rng: random.Random,
) -> list[int]:
    """Indices of up to `count` spawn points between min and max distance from the ego.

    max_distance_m <= 0 means no upper limit (small maps). Seeded, so reproducible.
    """
    ex, ey = ego_xy
    usable = [
        i
        for i, (x, y) in enumerate(points)
        if math.hypot(x - ex, y - ey) >= min_distance_m
        and (max_distance_m <= 0 or math.hypot(x - ex, y - ey) <= max_distance_m)
    ]
    rng.shuffle(usable)
    return usable[:count]


def plan_recycle(
    actors_xy: Sequence[tuple[float, float]],
    ego_xy: tuple[float, float],
    candidates_xy: Sequence[tuple[float, float]],
    far_m: float,
    min_m: float,
    max_m: float,
    clearance_m: float,
    max_moves: int,
    rng: random.Random,
) -> list[tuple[int, int]]:
    """Traffic bubble on a big map: which far-away actors move to which free spot.

    Actors further than far_m from the ego (farthest first, at most max_moves) are paired
    with candidate spots between min_m and max_m from the ego that are at least
    clearance_m from every actor and from each other. Returns (actor index, spot index).
    """
    ex, ey = ego_xy

    def dist(p: tuple[float, float], q: tuple[float, float]) -> float:
        return math.hypot(p[0] - q[0], p[1] - q[1])

    far = sorted(
        (i for i, p in enumerate(actors_xy) if dist(p, (ex, ey)) > far_m),
        key=lambda i: -dist(actors_xy[i], (ex, ey)),
    )[:max_moves]
    if not far:
        return []
    spots = [i for i, p in enumerate(candidates_xy) if min_m <= dist(p, (ex, ey)) <= max_m]
    rng.shuffle(spots)
    taken: list[tuple[float, float]] = list(actors_xy)
    moves: list[tuple[int, int]] = []
    for spot in spots:
        if len(moves) == len(far):
            break
        p = candidates_xy[spot]
        if all(dist(p, q) >= clearance_m for q in taken):
            moves.append((far[len(moves)], spot))
            taken.append(p)
    return moves


def describe(bp: Any) -> BlueprintInfo:
    base = bp.get_attribute("base_type").as_str() if bp.has_attribute("base_type") else ""
    wheels = (
        bp.get_attribute("number_of_wheels").as_int() if bp.has_attribute("number_of_wheels") else 0
    )
    return BlueprintInfo(bp.id, base, wheels)


@dataclass
class CityTraffic:
    vehicles: list[int] = field(default_factory=list)
    cyclists: list[int] = field(default_factory=list)
    walkers: list[int] = field(default_factory=list)
    controllers: list[int] = field(default_factory=list)

    @classmethod
    def spawn(cls, sim: CarlaHandles, cfg: TrafficConfig, ego: Any) -> CityTraffic:
        rng = random.Random(cfg.seed)
        traffic = cls()
        sim.tick()  # a new actor reports location (0, 0, 0) until the world has stepped
        _configure_tm(sim, cfg)
        traffic._spawn_vehicles(sim, cfg, ego, rng)
        traffic._spawn_walkers(sim, cfg, ego, rng)
        log.info(
            "traffic: %d vehicles, %d cyclists, %d pedestrians (asked %d/%d/%d, seed %d)",
            len(traffic.vehicles),
            len(traffic.cyclists),
            len(traffic.walkers),
            cfg.vehicles,
            cfg.cyclists,
            cfg.walkers,
            cfg.seed,
        )
        return traffic

    def _spawn_vehicles(
        self, sim: CarlaHandles, cfg: TrafficConfig, ego: Any, rng: random.Random
    ) -> None:
        import carla

        library = sim.world.get_blueprint_library()
        infos = {b.id: b for b in library.filter("vehicle.*")}
        described = [describe(b) for b in infos.values()]
        cars = vehicle_pool(described, cfg.vehicle_types, cfg.exclude_vehicles)
        bikes = cyclist_pool(described)
        if cfg.vehicles and not cars:
            raise LookupError(f"no vehicle blueprints of types {cfg.vehicle_types}")
        if cfg.cyclists and not bikes:
            log.warning("no bicycle blueprints on this server; no cyclists")

        spawn_points = sim.world.get_map().get_spawn_points()
        ego_loc = ego.get_location()
        chosen = pick_spawn_points(
            [(p.location.x, p.location.y) for p in spawn_points],
            (ego_loc.x, ego_loc.y),
            cfg.vehicles + (cfg.cyclists if bikes else 0),
            cfg.min_spawn_distance_m,
            cfg.max_spawn_distance_m,
            rng,
        )
        n_cars = min(cfg.vehicles, len(chosen))
        plan = [(i, rng.choice(cars), False) for i in chosen[:n_cars]]
        plan += [(i, rng.choice(bikes), True) for i in chosen[n_cars:]] if bikes else []
        if len(chosen) < cfg.vehicles + cfg.cyclists:
            log.warning("only %d free spawn points for vehicles + cyclists", len(chosen))

        port = sim.traffic_manager.get_port()
        batch = []
        for index, bp_id, _ in plan:
            bp = infos[bp_id]
            if bp.has_attribute("color"):
                bp.set_attribute("color", rng.choice(bp.get_attribute("color").recommended_values))
            bp.set_attribute("role_name", "autopilot")
            batch.append(
                carla.command.SpawnActor(bp, spawn_points[index]).then(
                    carla.command.SetAutopilot(carla.command.FutureActor, True, port)
                )
            )
        results = sim.client.apply_batch_sync(batch, True)
        errors = [r.error for r in results if r.error]
        if errors:
            log.info("%d vehicle spawn(s) failed, e.g. %s", len(errors), errors[0])

        ids = [r.actor_id for r in results if not r.error]
        is_bike = {r.actor_id: p[2] for r, p in zip(results, plan, strict=True) if not r.error}
        for actor in sim.world.get_actors(ids):
            sim.actors.add(actor)
            if is_bike[actor.id]:
                self.cyclists.append(actor.id)
                tm = sim.traffic_manager
                tm.vehicle_percentage_speed_difference(actor, cfg.cyclist_speed_difference_pct)
                tm.auto_lane_change(actor, False)
                tm.vehicle_lane_offset(actor, cfg.cyclist_lane_offset_m)
            else:
                self.vehicles.append(actor.id)

    def _spawn_walkers(
        self, sim: CarlaHandles, cfg: TrafficConfig, ego: Any, rng: random.Random
    ) -> None:
        if cfg.walkers == 0:
            return
        import carla

        world = sim.world
        world.set_pedestrians_seed(cfg.seed)
        world.set_pedestrians_cross_factor(cfg.walker_cross_factor)
        library = world.get_blueprint_library()
        walker_bps = sorted(library.filter("walker.pedestrian.*"), key=lambda b: b.id)
        controller_bp = library.find("controller.ai.walker")

        locations = near_navigation_points(world, ego.get_location(), cfg, cfg.walkers)
        batch = []
        for loc in locations:
            bp = rng.choice(walker_bps)
            if bp.has_attribute("is_invincible"):
                bp.set_attribute("is_invincible", "false")
            loc.z += cfg.walker_spawn_height_m  # spawning at navmesh height collides
            batch.append(carla.command.SpawnActor(bp, carla.Transform(loc)))
        walker_ids = [r.actor_id for r in sim.client.apply_batch_sync(batch, True) if not r.error]
        sim.tick()  # walkers must exist on the server before their controllers attach

        batch = [carla.command.SpawnActor(controller_bp, carla.Transform(), w) for w in walker_ids]
        results = sim.client.apply_batch_sync(batch, True)
        pairs = [(r.actor_id, w) for r, w in zip(results, walker_ids, strict=True) if not r.error]
        for actor in world.get_actors(walker_ids):
            sim.actors.add(actor)
        for actor in world.get_actors([c for c, _ in pairs]):
            sim.actors.add(actor)
        for _ in range(cfg.walker_settle_frames):
            sim.tick()

        for controller in world.get_actors([c for c, _ in pairs]):
            controller.start()
            dest = world.get_random_location_from_navigation()
            if dest is not None:
                controller.go_to_location(dest)
            controller.set_max_speed(
                rng.uniform(cfg.walker_speed_min_mps, cfg.walker_speed_max_mps)
            )
        self.walkers = [w for _, w in pairs]
        self.controllers = [c for c, _ in pairs]


class TrafficBubble:
    """Big maps: keeps the city alive around the driver by moving cars, bikes and people
    that were left far behind to free spots near the driver (see plan_recycle).

    CARLA 1.0 has no built-in way to do this (no dormant-actor respawn). Call step() only
    between the world wait and world step of a frame (see sim/CLAUDE.md).
    """

    def __init__(self, sim: CarlaHandles, traffic: CityTraffic, cfg: TrafficConfig) -> None:
        import carla

        self._sim = sim
        self._traffic = traffic
        self._cfg = cfg
        self._rng = random.Random(cfg.seed)
        town = sim.world.get_map()
        self._road_spots = town.get_spawn_points()
        self._road_xy = [(p.location.x, p.location.y) for p in self._road_spots]
        self._walk_spots = []
        for p in self._road_spots:  # the pavement next to each road spawn point
            wp = town.get_waypoint(
                p.location, project_to_road=True, lane_type=carla.LaneType.Sidewalk
            )
            if wp is not None:
                self._walk_spots.append(wp.transform.location)
        self._walk_xy = [(loc.x, loc.y) for loc in self._walk_spots]
        self._controller_of = dict(zip(traffic.walkers, traffic.controllers, strict=True))
        self.moved = 0
        self.moved_by_kind: dict[str, int] = {"car": 0, "person": 0}
        self.moves_per_actor: dict[int, int] = {}
        log.info(
            "traffic bubble: %d road and %d pavement spots", len(self._road_xy), len(self._walk_xy)
        )

    def step(self, ego_xy: tuple[float, float]) -> None:
        cfg = self._cfg
        world = self._sim.world
        cars = list(world.get_actors(self._traffic.vehicles + self._traffic.cyclists))
        people = list(world.get_actors(self._traffic.walkers))
        everyone = [(a.get_location().x, a.get_location().y) for a in cars + people]
        budget = cfg.recycle_max_per_round
        car_moves = plan_recycle(
            everyone[: len(cars)],
            ego_xy,
            self._road_xy,
            cfg.recycle_far_m,
            cfg.recycle_min_m,
            cfg.recycle_max_m,
            cfg.recycle_clearance_m,
            budget,
            self._rng,
        )
        for actor_i, spot_i in car_moves:
            self._move_car(cars[actor_i], self._road_spots[spot_i])
        budget -= len(car_moves)
        if budget <= 0 or not people:
            return
        people_moves = plan_recycle(
            everyone[len(cars) :],
            ego_xy,
            self._walk_xy,
            cfg.recycle_far_m,
            cfg.recycle_min_m,
            cfg.recycle_max_m,
            cfg.recycle_clearance_m,
            budget,
            self._rng,
        )
        for actor_i, spot_i in people_moves:
            self._move_person(people[actor_i], self._walk_spots[spot_i])

    def _move_car(self, car: Any, spot: Any) -> None:
        import carla

        car.set_target_velocity(carla.Vector3D())
        car.set_transform(spot)
        self._count(car.id, "car")

    def _move_person(self, walker: Any, spot: Any) -> None:
        import carla

        controller = self._sim.world.get_actor(self._controller_of.get(walker.id, 0))
        if controller is None:
            return
        controller.stop()
        walker.set_location(
            carla.Location(spot.x, spot.y, spot.z + self._cfg.walker_spawn_height_m)
        )
        controller.start()
        dest = self._sim.world.get_random_location_from_navigation()
        if dest is not None:
            controller.go_to_location(dest)
        self._count(walker.id, "person")

    def _count(self, actor_id: int, kind: str) -> None:
        self.moved += 1
        self.moved_by_kind[kind] += 1
        self.moves_per_actor[actor_id] = self.moves_per_actor.get(actor_id, 0) + 1


def near_navigation_points(world: Any, centre: Any, cfg: TrafficConfig, count: int) -> list[Any]:
    """Random pedestrian (navmesh) points, preferring ones near `centre` on large maps.

    Draws up to walker_search_draws points and keeps those within max_spawn_distance_m
    (0 = anywhere). Falls back to any point if too few are near.
    """
    near, anywhere = [], []
    for _ in range(max(count, cfg.walker_search_draws)):
        loc = world.get_random_location_from_navigation()
        if loc is None:
            continue
        d = math.hypot(loc.x - centre.x, loc.y - centre.y)
        if cfg.max_spawn_distance_m <= 0 or d <= cfg.max_spawn_distance_m:
            if d >= cfg.min_spawn_distance_m:
                near.append(loc)
        else:
            anywhere.append(loc)
        if len(near) >= count:
            break
    return (near + anywhere)[:count]


def _configure_tm(sim: CarlaHandles, cfg: TrafficConfig) -> None:
    tm = sim.traffic_manager
    tm.set_random_device_seed(cfg.seed)
    tm.global_percentage_speed_difference(cfg.speed_difference_pct)
    tm.set_global_distance_to_leading_vehicle(cfg.follow_distance_m)
    if cfg.hybrid_physics_radius_m > 0:
        tm.set_hybrid_physics_mode(True)
        tm.set_hybrid_physics_radius(cfg.hybrid_physics_radius_m)
