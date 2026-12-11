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
from collections.abc import Callable, Sequence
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


@dataclass(frozen=True)
class DriverView:
    """Where the driver is and which way the camera looks (CARLA yaw, degrees)."""

    x: float
    y: float
    yaw_deg: float

    def distance(self, p: tuple[float, float]) -> float:
        return math.hypot(p[0] - self.x, p[1] - self.y)

    def can_see(self, p: tuple[float, float], half_angle_deg: float) -> bool:
        """True if p lies inside the forward view cone (any distance)."""
        bearing = math.degrees(math.atan2(p[1] - self.y, p[0] - self.x))
        off = (bearing - self.yaw_deg + 180.0) % 360.0 - 180.0
        return abs(off) < half_angle_deg


@dataclass(frozen=True)
class SpotRing:
    """Distance band around the driver where traffic may appear (max_m 0 = no limit)."""

    min_m: float
    max_m: float

    def accepts(self, view: DriverView, p: tuple[float, float]) -> bool:
        d = view.distance(p)
        return d >= self.min_m and (self.max_m <= 0 or d <= self.max_m)


Hidden = Callable[[tuple[float, float]], bool]  # True if the driver cannot see this spot


class SightCheck:
    """Decides whether the driver can see a spot, GTA-style: outside the view cone it is
    hidden; inside, it is hidden only if `blocked` (a line-of-sight ray, ~5.5 ms each in
    CARLA) says a building, tree or hill is in the way. At most ray_budget rays per check
    round; when they run out, in-view spots count as visible."""

    def __init__(
        self,
        view: DriverView,
        half_angle_deg: float,
        blocked: Callable[[tuple[float, float]], bool],
        ray_budget: int,
    ) -> None:
        self.view = view
        self.half_angle_deg = half_angle_deg
        self.blocked = blocked
        self.rays_left = ray_budget
        self.rays = 0
        self.blocked_count = 0

    def __call__(self, p: tuple[float, float]) -> bool:
        if not self.view.can_see(p, self.half_angle_deg):
            return True
        if self.rays_left <= 0:
            return False
        self.rays_left -= 1
        self.rays += 1
        hit = self.blocked(p)
        self.blocked_count += hit
        return hit


def ahead_first(view: DriverView, spots: list[int], xy: Sequence[tuple[float, float]]) -> None:
    """Sort spot indices in place: those ahead of the driver (within 90 deg) first, so new
    traffic shows up where the driver is heading (keeps the shuffled order in each group)."""
    spots.sort(key=lambda i: not view.can_see(xy[i], 90.0))


def pick_spawn_points(
    points: Sequence[tuple[float, float]],
    view: DriverView,
    ring: SpotRing,
    count: int,
    rng: random.Random,
) -> list[int]:
    """Indices of up to `count` spawn points the ring accepts. Seeded, so reproducible."""
    usable = [i for i, p in enumerate(points) if ring.accepts(view, p)]
    rng.shuffle(usable)
    return usable[:count]


def plan_recycle(
    actors_xy: Sequence[tuple[float, float]],
    view: DriverView,
    candidates_xy: Sequence[tuple[float, float]],
    far_m: float,
    ring: SpotRing,
    clearance_m: float,
    max_moves: int,
    rng: random.Random,
    hidden: Hidden,
) -> list[tuple[int, int]]:
    """Traffic bubble on a big map: which far-away actors move to which free spot.

    Actors further than far_m from the driver (farthest first, at most max_moves) are
    paired with spots in the ring that the driver cannot see (`hidden`), preferring spots
    ahead, at least clearance_m from every actor and from each other.
    Returns (actor index, spot index) pairs.
    """
    far = sorted(
        (i for i, p in enumerate(actors_xy) if view.distance(p) > far_m),
        key=lambda i: -view.distance(actors_xy[i]),
    )[:max_moves]
    if not far:
        return []
    spots = [i for i, p in enumerate(candidates_xy) if ring.accepts(view, p)]
    rng.shuffle(spots)
    ahead_first(view, spots, candidates_xy)
    taken: list[tuple[float, float]] = list(actors_xy)
    moves: list[tuple[int, int]] = []
    for spot in spots:
        if len(moves) == len(far):
            break
        p = candidates_xy[spot]
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) >= clearance_m for q in taken) and hidden(p):
            moves.append((far[len(moves)], spot))
            taken.append(p)
    return moves


class NavPool:
    """Pedestrian navigation points near the driver, collected a few at a time.

    CARLA streams the pedestrian navmesh in around the viewer (about +-1 km on Town12) and
    each random navmesh point costs ~10 ms (measured 2026-12-11), so points are sampled
    one at a time while driving and kept while they are within keep_m of the driver.
    Only these points are safe targets for moving a pedestrian: elsewhere the walker AI
    cannot steer and the pedestrian falls over.
    """

    def __init__(self, keep_m: float, capacity: int) -> None:
        self.keep_m = keep_m
        self.capacity = capacity
        self.points: list[tuple[float, float, float]] = []

    def add(self, view: DriverView, p: tuple[float, float, float]) -> None:
        self.points = [q for q in self.points if view.distance(q[:2]) <= self.keep_m]
        if view.distance(p[:2]) <= self.keep_m and len(self.points) < self.capacity:
            self.points.append(p)

    def take(
        self,
        view: DriverView,
        ring: SpotRing,
        taken: Sequence[tuple[float, float]],
        clearance_m: float,
        hidden: Hidden,
    ) -> tuple[float, float, float] | None:
        """Remove and return a point in the ring that the driver cannot see, clear of
        everyone in `taken`, preferring points ahead of the driver."""
        order = list(range(len(self.points)))
        ahead_first(view, order, [p[:2] for p in self.points])
        for i in order:
            p = self.points[i]
            if (
                ring.accepts(view, p[:2])
                and all(math.hypot(p[0] - q[0], p[1] - q[1]) >= clearance_m for q in taken)
                and hidden(p[:2])
            ):
                return self.points.pop(i)
        return None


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
    def spawn(
        cls,
        sim: CarlaHandles,
        cfg: TrafficConfig,
        ego: Any,
        road_spots: Sequence[Any],
    ) -> CityTraffic:
        """road_spots: road_spawn_points(). Traffic may start anywhere in the distance ring,
        ahead too: this runs before the first picture, and the world steps
        traffic_settle_frames afterwards so nothing is seen dropping into place."""
        rng = random.Random(cfg.seed)
        traffic = cls()
        sim.tick()  # a new actor reports location (0, 0, 0) until the world has stepped
        _configure_tm(sim, cfg)
        view = driver_view(ego)
        ring = SpotRing(cfg.min_spawn_distance_m, cfg.max_spawn_distance_m)
        traffic._spawn_vehicles(sim, cfg, view, ring, road_spots, rng)
        traffic._spawn_walkers(sim, cfg, view, ring, rng)
        for _ in range(cfg.traffic_settle_frames):
            sim.tick()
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
        self,
        sim: CarlaHandles,
        cfg: TrafficConfig,
        view: DriverView,
        ring: SpotRing,
        road_spots: Sequence[Any],
        rng: random.Random,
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

        spawn_points = road_spots
        chosen = pick_spawn_points(
            [(p.location.x, p.location.y) for p in spawn_points],
            view,
            ring,
            cfg.vehicles + (cfg.cyclists if bikes else 0),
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
        self,
        sim: CarlaHandles,
        cfg: TrafficConfig,
        view: DriverView,
        ring: SpotRing,
        rng: random.Random,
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

        # never the whole map: the navmesh only exists near the streamed area (sim/CLAUDE.md)
        max_m = min(ring.max_m or cfg.walker_recycle_max_m, cfg.walker_recycle_max_m)
        people_ring = SpotRing(ring.min_m, max_m)
        locations = near_navigation_points(
            world, view, people_ring, cfg.walkers, cfg.walker_search_draws
        )
        if len(locations) < cfg.walkers:
            log.warning(
                "only %d pavement spots found for %d pedestrians", len(locations), cfg.walkers
            )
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
    that were left far behind to free spots near the driver, always out of view.

    Cars go to road spawn points outside junctions; people only to real navmesh points
    from a NavPool (sample_navigation fills it, one ~10 ms draw per call). CARLA 1.0 has
    no built-in way to do this (no dormant-actor respawn). Call the methods only between
    the world wait and world step of a frame (see sim/CLAUDE.md).
    """

    def __init__(
        self,
        sim: CarlaHandles,
        traffic: CityTraffic,
        cfg: TrafficConfig,
        road_spots: Sequence[Any],
        hidden_half_angle_deg: float,
    ) -> None:
        self._sim = sim
        self._traffic = traffic
        self._cfg = cfg
        self._rng = random.Random(cfg.seed)
        self._road_spots = list(road_spots)
        self._road_xy = [(p.location.x, p.location.y) for p in self._road_spots]
        self._hidden_half_angle_deg = hidden_half_angle_deg
        self._car_ring = SpotRing(cfg.recycle_min_m, cfg.recycle_max_m)
        self._walker_ring = SpotRing(cfg.recycle_min_m, cfg.walker_recycle_max_m)
        self._ground_z = {(p.location.x, p.location.y): p.location.z for p in self._road_spots}
        self._occluders = set(cfg.occluder_labels)
        self.sight_rays = 0
        self.sight_blocked = 0  # in-view spots hidden behind buildings etc.
        self._nav = NavPool(cfg.walker_recycle_max_m, cfg.walker_pool_capacity)
        self._controller_of = dict(zip(traffic.walkers, traffic.controllers, strict=True))
        library = sim.world.get_blueprint_library()
        self._walker_bps = sorted(library.filter("walker.pedestrian.*"), key=lambda b: b.id)
        self._controller_bp = library.find("controller.ai.walker")
        # people respawned last round, waiting for their AI (it needs the body to exist)
        self._pending_walkers: list[int] = []
        self.moved_by_kind: dict[str, int] = {"car": 0, "person": 0}
        self.moves_per_actor: dict[int, int] = {}
        # moved people are checked one round later: walking (moved >= walker_walking_min_m) or not;
        # a start() can be dropped silently (CARLA skill spawn-walkers), so retry once
        self._check_people: dict[int, tuple[tuple[float, float], int]] = {}
        # the first-spawn pedestrians get the same check (are freshly spawned people reliable?)
        for walker in sim.world.get_actors(traffic.walkers):
            self._check_people[walker.id] = (_xy(walker), cfg.walker_restarts)
        self.people_walking = 0
        self.people_stuck = 0
        log.info("traffic bubble: %d road spots outside junctions", len(self._road_xy))

    @property
    def moved(self) -> int:
        return sum(self.moved_by_kind.values())

    def sample_navigation(self, view: DriverView) -> None:
        loc = self._sim.world.get_random_location_from_navigation()
        if loc is not None:
            self._nav.add(view, (loc.x, loc.y, loc.z))
            self._ground_z[(loc.x, loc.y)] = loc.z

    def _sight(self, view: DriverView, eye: Any) -> SightCheck:
        """Line of sight from the driver's eyes (camera) to roof height at a spot; only
        tall things (buildings, trees, hills, ...) count as blocking."""
        import carla

        cfg = self._cfg

        def blocked(p: tuple[float, float]) -> bool:
            z = self._ground_z.get(p, eye.z) + cfg.sight_target_height_m
            target = carla.Location(p[0], p[1], z)
            reach = eye.distance(target) - cfg.sight_margin_m
            hits = self._sim.world.cast_ray(eye, target)
            return any(
                str(h.label) in self._occluders and eye.distance(h.location) < reach for h in hits
            )

        return SightCheck(view, self._hidden_half_angle_deg, blocked, cfg.sight_rays_per_round)

    def step(self, view: DriverView, eye: Any) -> None:
        """eye: carla.Location of the driver's camera."""
        cfg = self._cfg
        self._attach_pending_walkers()
        hidden = self._sight(view, eye)
        world = self._sim.world
        cars = list(world.get_actors(self._traffic.vehicles + self._traffic.cyclists))
        people = list(world.get_actors(self._traffic.walkers))
        cars_xy = [_xy(a) for a in cars]
        people_xy = [_xy(a) for a in people]
        self._check_moved_people(people, people_xy)
        moves = plan_recycle(
            cars_xy,
            view,
            self._road_xy,
            cfg.recycle_far_m,
            self._car_ring,
            cfg.recycle_clearance_m,
            cfg.recycle_max_per_round,
            self._rng,
            hidden,
        )
        for actor_i, spot_i in moves:
            self._move_car(cars[actor_i], self._road_spots[spot_i])
            cars_xy[actor_i] = self._road_xy[spot_i]
        budget = cfg.recycle_max_per_round - len(moves)
        far = sorted(
            (i for i, p in enumerate(people_xy) if view.distance(p) > cfg.walker_recycle_far_m),
            key=lambda i: -view.distance(people_xy[i]),
        )
        for i in far[:budget]:
            taken = people_xy + cars_xy  # clear of everyone, incl. cars moved this round
            spot = self._nav.take(view, self._walker_ring, taken, cfg.recycle_clearance_m, hidden)
            if spot is None:
                break
            self._respawn_person(people[i], spot)
            people_xy[i] = spot[:2]
        self.sight_rays += hidden.rays
        self.sight_blocked += hidden.blocked_count

    def _check_moved_people(self, people: list[Any], people_xy: list[tuple[float, float]]) -> None:
        now = {a.id: (a, p) for a, p in zip(people, people_xy, strict=True)}
        pending, self._check_people = self._check_people, {}
        for walker_id, (start, retries) in pending.items():
            if walker_id not in now:
                continue  # removed by CARLA (e.g. hit by a car)
            walker, p = now[walker_id]
            if math.hypot(p[0] - start[0], p[1] - start[1]) >= self._cfg.walker_walking_min_m:
                self.people_walking += 1
            elif retries < self._cfg.walker_restarts:
                self._send_walking(walker)
                self._check_people[walker_id] = (p, retries + 1)
            else:
                self.people_stuck += 1

    def _move_car(self, car: Any, spot: Any) -> None:
        import carla

        car.set_target_velocity(carla.Vector3D())
        car.set_transform(spot)
        self._count(car.id, "car")

    def _respawn_person(self, walker: Any, spot: tuple[float, float, float]) -> None:
        """Replace a far pedestrian with a new one at a hidden navmesh spot. Teleporting
        a walker (AI stop, move, start) left ~half of them standing (2026-12-11); a fresh
        spawn walks reliably. Its AI is attached next round (_attach_pending_walkers)."""
        import carla

        actors = self._sim.actors
        controller = self._sim.world.get_actor(self._controller_of.pop(walker.id, 0))
        if controller is not None:
            controller.stop()
            actors.destroy(controller)
            self._traffic.controllers.remove(controller.id)
        actors.destroy(walker)
        self._traffic.walkers.remove(walker.id)
        x, y, z = spot
        bp = self._rng.choice(self._walker_bps)
        if bp.has_attribute("is_invincible"):
            bp.set_attribute("is_invincible", "false")
        where = carla.Transform(carla.Location(x, y, z + self._cfg.walker_spawn_height_m))
        new = self._sim.world.try_spawn_actor(bp, where)
        if new is None:
            return
        actors.add(new)
        self._pending_walkers.append(new.id)
        self._count(new.id, "person")

    def _attach_pending_walkers(self) -> None:
        import carla

        world = self._sim.world
        pending, self._pending_walkers = self._pending_walkers, []
        for walker in world.get_actors(pending):
            controller = world.spawn_actor(self._controller_bp, carla.Transform(), walker)
            self._sim.actors.add(controller)
            self._traffic.walkers.append(walker.id)
            self._traffic.controllers.append(controller.id)
            self._controller_of[walker.id] = controller.id
            controller.set_max_speed(
                self._rng.uniform(self._cfg.walker_speed_min_mps, self._cfg.walker_speed_max_mps)
            )
            self._send_walking(walker, controller)
            self._check_people[walker.id] = (_xy(walker), 0)

    def _send_walking(self, walker: Any, controller: Any = None) -> None:
        """(Re)start a pedestrian's AI towards a pooled navmesh point; after arriving the
        AI picks its own next targets."""
        import carla

        if controller is None:
            controller = self._sim.world.get_actor(self._controller_of.get(walker.id, 0))
            if controller is None:
                return
        controller.start()
        if self._nav.points:
            dx, dy, dz = self._rng.choice(self._nav.points)
            controller.go_to_location(carla.Location(dx, dy, dz))

    def _count(self, actor_id: int, kind: str) -> None:
        self.moved_by_kind[kind] += 1
        self.moves_per_actor[actor_id] = self.moves_per_actor.get(actor_id, 0) + 1


def _xy(actor: Any) -> tuple[float, float]:
    loc = actor.get_location()
    return (loc.x, loc.y)


def near_navigation_points(
    world: Any, view: DriverView, ring: SpotRing, count: int, max_draws: int
) -> list[Any]:
    """Up to `count` random pedestrian navmesh points that the ring accepts (near the
    driver, out of view). Each draw costs ~10 ms, so the search stops at max_draws."""
    found: list[Any] = []
    for _ in range(max_draws):
        loc = world.get_random_location_from_navigation()
        if loc is not None and ring.accepts(view, (loc.x, loc.y)):
            found.append(loc)
            if len(found) >= count:
                break
    return found


def road_spawn_points(town: Any) -> list[Any]:
    """The map's vehicle spawn points outside junctions. Half of Town12's 10422 points are
    inside a junction (2026-12-11), and a car placed there blocks it."""
    return [p for p in town.get_spawn_points() if not town.get_waypoint(p.location).is_junction]


def driver_view(actor: Any) -> DriverView:
    tf = actor.get_transform()
    return DriverView(tf.location.x, tf.location.y, tf.rotation.yaw)


def _configure_tm(sim: CarlaHandles, cfg: TrafficConfig) -> None:
    tm = sim.traffic_manager
    tm.set_random_device_seed(cfg.seed)
    tm.global_percentage_speed_difference(cfg.speed_difference_pct)
    tm.set_global_distance_to_leading_vehicle(cfg.follow_distance_m)
    if cfg.hybrid_physics_radius_m > 0:
        tm.set_hybrid_physics_mode(True)
        tm.set_hybrid_physics_radius(cfg.hybrid_physics_radius_m)
