"""City life: autopilot cars, cyclists and wandering pedestrians.

    traffic = CityTraffic.spawn(sim, cfg.session.traffic, ego.vehicle)

Cars and bikes are driven by CARLA's Traffic Manager (TM), pedestrians by CARLA's
walker AI (one `controller.ai.walker` per pedestrian). Everything is seeded with
`traffic.seed`, so the same seed gives the same city, and every actor goes into the
ActorRegistry so `carla_session` removes it at the end.

On a large map (Town12, Town15) CARLA only simulates actors near the driver's car
(`actor_active_distance_m`). The TM moves far-away ("dormant") cars back near the
driver; pedestrians are spawned near the start and topped up by WalkerRecycler.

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
    if cfg.max_spawn_distance_m > 0:  # large map: bring far-away cars back near the driver
        tm.set_respawn_dormant_vehicles(True)
        tm.set_boundaries_respawn_dormant_vehicles(
            cfg.min_spawn_distance_m, cfg.max_spawn_distance_m
        )
