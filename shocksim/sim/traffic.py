"""City life: autopilot cars, cyclists and wandering pedestrians.

    traffic = CityTraffic.spawn(sim, cfg.session.traffic, ego.vehicle)

Cars and bikes are driven by CARLA's Traffic Manager (TM), pedestrians by CARLA's
walker AI (one `controller.ai.walker` per pedestrian). Everything is seeded with
`traffic.seed`, so the same seed gives the same city, and every actor goes into the
ActorRegistry so `carla_session` removes it at the end.

max_spawn_distance_m keeps traffic near the driver; 0 (whole map) suits Town10HD.
TrafficKeeper moves stuck cars out of the way on every map and, on big maps (Town12,
recycle_far_m > 0), keeps the traffic around the driver by moving far-away actors to
free spots near the driver, always where the driver cannot see.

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
        rear_half_angle_deg: float = 0.0,
    ) -> None:
        """rear_half_angle_deg: the mirrors see this far off straight back (0 = none)."""
        self.view = view
        self.behind = DriverView(view.x, view.y, view.yaw_deg + 180.0)
        self.rear_half_angle_deg = rear_half_angle_deg
        self.half_angle_deg = half_angle_deg
        self.blocked = blocked
        self.rays_left = ray_budget
        self.rays = 0
        self.blocked_count = 0

    def __call__(self, p: tuple[float, float]) -> bool:
        in_mirror = self.rear_half_angle_deg > 0 and self.behind.can_see(
            p, self.rear_half_angle_deg
        )
        if not in_mirror and not self.view.can_see(p, self.half_angle_deg):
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
    movers: Sequence[int] | None = None,
) -> list[tuple[int, int]]:
    """Traffic bubble on a big map: which far-away actors move to which free spot.

    Actors further than far_m from the driver (farthest first, at most max_moves; or the
    given `movers`, e.g. stuck cars) are paired with spots in the ring that the driver
    cannot see (`hidden`), preferring spots ahead, at least clearance_m from every actor
    and from each other. Returns (actor index, spot index) pairs.
    """
    if movers is None:
        movers = sorted(
            (i for i, p in enumerate(actors_xy) if view.distance(p) > far_m),
            key=lambda i: -view.distance(actors_xy[i]),
        )
    far = list(movers)[:max_moves]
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


def group_spots(
    center: tuple[float, float], size: int, spacing_m: float, rng: random.Random
) -> list[tuple[float, float, float]]:
    """Where the people of a standing group stand: (x, y, yaw_deg), evenly round a small
    circle (spacing_m apart), each facing the middle as if talking. One person stands at
    the centre facing a random way (someone waiting)."""
    if size <= 1:
        return [(center[0], center[1], rng.uniform(-180.0, 180.0))]
    radius = spacing_m / (2.0 * math.sin(math.pi / size))
    turn = rng.uniform(0.0, 2.0 * math.pi)
    spots = []
    for k in range(size):
        a = turn + 2.0 * math.pi * k / size
        x, y = center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)
        spots.append((x, y, math.degrees(a) + 180.0))  # looking back at the centre
    return spots


class StillWatch:
    """How long each car has stood still for no reason (not at a red light). Cars stuck
    longer than limit_s are reported; any movement or a red light resets the count."""

    def __init__(self, limit_s: float, still_mps: float = 0.5) -> None:
        self.limit_s = limit_s
        self.still_mps = still_mps
        self._still_s: dict[int, float] = {}

    def update(self, cars: Sequence[tuple[int, float, bool]], dt_s: float) -> list[int]:
        """cars: (id, speed m/s, waiting at a traffic light). Returns the stuck ids."""
        now: dict[int, float] = {}
        for car_id, speed, at_light in cars:
            if speed < self.still_mps and not at_light:
                now[car_id] = self._still_s.get(car_id, 0.0) + dt_s
        self._still_s = now
        return [i for i, s in now.items() if s >= self.limit_s]

    def forget(self, car_id: int) -> None:
        self._still_s.pop(car_id, None)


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
    groups: list[list[int]] = field(default_factory=list)  # standing people, by group
    driver: dict[int, tuple[float, float]] = field(default_factory=dict)  # car -> speed %, gap m

    @classmethod
    def spawn(
        cls,
        sim: CarlaHandles,
        cfg: TrafficConfig,
        ego: Any,
        town: Any,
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
        traffic._spawn_walkers(sim, cfg, town, view, ring, rng)
        for _ in range(cfg.traffic_settle_frames):
            sim.tick()
        log.info(
            "traffic: %d vehicles, %d cyclists, %d pedestrians walking, %d standing in %d "
            "groups (asked %d/%d/%d/%d, seed %d)",
            len(traffic.vehicles),
            len(traffic.cyclists),
            len(traffic.walkers),
            sum(len(g) for g in traffic.groups),
            len(traffic.groups),
            cfg.vehicles,
            cfg.cyclists,
            cfg.walkers,
            cfg.standing_people,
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
                tune_cyclist(sim.traffic_manager, actor, cfg)
            else:
                self.vehicles.append(actor.id)
                pct = cfg.speed_difference_pct + rng.uniform(-1, 1) * cfg.speed_spread_pct
                gap = max(0.5, cfg.follow_distance_m + rng.uniform(-1, 1) * cfg.follow_spread_m)
                self.driver[actor.id] = (pct, gap)
                tune_driver(sim.traffic_manager, actor, pct, gap)

    def _spawn_walkers(
        self,
        sim: CarlaHandles,
        cfg: TrafficConfig,
        town: Any,
        view: DriverView,
        ring: SpotRing,
        rng: random.Random,
    ) -> None:
        sizes = group_sizes(cfg.standing_people, cfg.standing_group_max, rng)
        if cfg.walkers + len(sizes) == 0:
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
        wanted = cfg.walkers + len(sizes)
        locations = near_navigation_points(
            world, view, people_ring, wanted, cfg.walker_search_draws, sim.tick
        )
        if len(locations) < wanted:
            log.warning("only %d pavement spots found for %d wanted", len(locations), wanted)
        # standing groups first (few, and they make the street look lived in), then walkers
        group_centres, locations = locations[: len(sizes)], locations[len(sizes) :]
        for size, centre in zip(sizes, group_centres, strict=False):
            group = spawn_group(sim, town, walker_bps, centre, size, cfg, rng)
            if group:
                self.groups.append(group)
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


def group_sizes(people: int, largest: int, rng: random.Random) -> list[int]:
    """Split `people` into standing groups of 1..largest (seeded)."""
    sizes: list[int] = []
    while sum(sizes) < people:
        sizes.append(min(rng.randint(1, largest), people - sum(sizes)))
    return sizes


def spawn_group(
    sim: CarlaHandles,
    town: Any,
    walker_bps: Sequence[Any],
    centre: Any,
    size: int,
    cfg: TrafficConfig,
    rng: random.Random,
) -> list[int]:
    """Standing people round a navmesh point, facing each other. They get no walker AI,
    so they cost almost nothing. Nobody stands on a driving lane (the navmesh includes
    crossings): such a group is left out. Returns the ids that spawned."""
    import carla

    spots = group_spots((centre.x, centre.y), size, cfg.standing_spacing_m, rng)
    if any(on_driving_lane(town, x, y, centre.z) for x, y, _ in spots):
        return []
    batch = []
    for x, y, yaw in spots:
        bp = rng.choice(walker_bps)
        if bp.has_attribute("is_invincible"):
            bp.set_attribute("is_invincible", "false")
        where = carla.Location(x, y, centre.z + cfg.walker_spawn_height_m)
        batch.append(carla.command.SpawnActor(bp, carla.Transform(where, carla.Rotation(yaw=yaw))))
    ids = [r.actor_id for r in sim.client.apply_batch_sync(batch, True) if not r.error]
    for actor in sim.world.get_actors(ids):
        sim.actors.add(actor)
    return ids


class TrafficKeeper:
    """Keeps the traffic natural while driving, on every map. Call step() every few
    seconds, only between the world wait and world step of a frame (sim/CLAUDE.md).

    Every map: a car that stands still for stuck_after_s without a red light (a Traffic
    Manager car that lost its way, or a jam) is moved to a free road spot nobody can see,
    but only while nobody can see it either and it is not near the driver.

    Big maps (recycle_far_m > 0, "the bubble"): cars, bikes, people and standing groups
    left far behind are moved near the driver, always out of sight, and people missing
    from the start (the navmesh had too few points then) are added. Cars go to road spawn
    points outside junctions at road height (spawn points float 0.5-0.9 m up, so cars
    dropped in); people only to real navmesh points from a NavPool (sample_navigation
    fills it, one ~10 ms draw per call). CARLA 1.0 has no built-in way to do this.
    """

    def __init__(
        self,
        sim: CarlaHandles,
        traffic: CityTraffic,
        cfg: TrafficConfig,
        town: Any,
        road_spots: Sequence[Any],
        hidden_half_angle_deg: float,
        mirror_half_angle_deg: float = 0.0,
    ) -> None:
        self._sim = sim
        self._mirror_half_angle_deg = mirror_half_angle_deg
        self._traffic = traffic
        self._cfg = cfg
        self._town = town
        self.bubble = cfg.recycle_far_m > 0
        self._rng = random.Random(cfg.seed)
        self._road_spots = list(road_spots)
        self._road_xy = [(p.location.x, p.location.y) for p in self._road_spots]
        self._road_z = [town.get_waypoint(p.location).transform.location.z for p in road_spots]
        self._static_spots = len(self._road_spots)  # the rest are made along the road ahead
        self._hidden_half_angle_deg = hidden_half_angle_deg
        self._car_ring = SpotRing(cfg.recycle_min_m, cfg.recycle_max_m)
        self._walker_ring = SpotRing(cfg.recycle_min_m, cfg.walker_recycle_max_m)
        self._ground_z = dict(zip(self._road_xy, self._road_z, strict=True))
        self._occluders = set(cfg.occluder_labels)
        self._port = sim.traffic_manager.get_port()
        self.sight_rays = 0
        self.sight_blocked = 0  # in-view spots hidden behind buildings etc.
        self._nav = NavPool(cfg.walker_recycle_max_m, cfg.walker_pool_capacity)
        self._controller_of = dict(zip(traffic.walkers, traffic.controllers, strict=True))
        library = sim.world.get_blueprint_library()
        self._walker_bps = sorted(library.filter("walker.pedestrian.*"), key=lambda b: b.id)
        self._controller_bp = library.find("controller.ai.walker")
        # people spawned last round, waiting for their AI (it needs the body to exist)
        self._pending_walkers: list[int] = []
        self.moved_by_kind: dict[str, int] = {
            "car": 0,
            "stuck car": 0,
            "person": 0,
            "group": 0,
            "new person": 0,
        }
        self.moves_per_actor: dict[int, int] = {}
        self._watch = StillWatch(cfg.stuck_after_s, cfg.still_speed_mps)
        self._near_sum = 0  # how many cars are near the driver, summed over the rounds
        self._near_n = 0
        self._near_min = 10**6
        self.stuck_seen = 0  # cars that became stuck (moved or not)
        self._stuck_logged: set[int] = set()
        self.queued_at_red = 0  # long-still cars that were only queueing at a red light
        self._queued_logged: set[int] = set()
        # moved cars are checked until moved_check_s later: did they drive off?
        self._check_cars: dict[int, tuple[tuple[float, float], float]] = {}
        self.cars_driving = 0
        self.cars_standing = 0
        # moved people are checked one round later: walking (moved >= walker_walking_min_m) or not;
        # a start() can be dropped silently (CARLA skill spawn-walkers), so retry once
        self._check_people: dict[int, tuple[tuple[float, float], int]] = {}
        for walker in sim.world.get_actors(traffic.walkers):
            self._check_people[walker.id] = (_xy(walker), cfg.walker_restarts)
        self.people_walking = 0
        self.people_stuck = 0
        self.spawn_failures = 0
        log.info(
            "traffic keeper: %d road spots outside junctions, bubble %s",
            len(self._road_xy),
            "on" if self.bubble else "off (whole-map traffic)",
        )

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

        return SightCheck(
            view,
            self._hidden_half_angle_deg,
            blocked,
            cfg.sight_rays_per_round,
            self._mirror_half_angle_deg,
        )

    def step(self, view: DriverView, eye: Any, now_s: float, dt_s: float) -> None:
        """eye: carla.Location of the driver's camera; dt_s: time since the last step."""
        cfg = self._cfg
        self._attach_pending_walkers()
        hidden = self._sight(view, eye)
        if self.bubble:
            self._add_ahead_spots(eye)

        def appear(p: tuple[float, float]) -> bool:
            """May a car appear here: far away (a dot), or hidden from the driver."""
            return view.distance(p) >= cfg.appear_far_m or hidden(p)

        cars = list(self._sim.world.get_actors(self._traffic.vehicles + self._traffic.cyclists))
        cars_xy = []
        for car in cars:
            loc = car.get_location()
            cars_xy.append((loc.x, loc.y))
            self._ground_z[cars_xy[-1]] = loc.z
        near = sum(1 for p in cars_xy if view.distance(p) < 300.0)
        self._near_sum += near
        self._near_n += 1
        self._near_min = min(self._near_min, near)
        self._check_moved_cars(cars, cars_xy, now_s)
        budget = cfg.recycle_max_per_round

        status = [(a.id, _speed_mps(a), a.is_at_traffic_light()) for a in cars]
        stuck = set(self._watch.update(status, dt_s))
        # the first car at a red light says so (at_light above); the queue behind it does
        # not, so look along the lane for a red light (only for the few still cars)
        for a in cars:
            if a.id in stuck and self._red_light_ahead(a):
                stuck.discard(a.id)
                self.queued_at_red += a.id not in self._queued_logged
                self._queued_logged.add(a.id)
        new_stuck = stuck - self._stuck_logged
        self._stuck_logged = stuck
        self.stuck_seen += len(new_stuck)
        for i, a in enumerate(cars):
            if a.id in new_stuck:
                self._log_stuck(a, cars_xy[i], cars, cars_xy, view)
        movers = [
            i
            for i, a in enumerate(cars)
            if a.id in stuck
            and view.distance(cars_xy[i]) >= cfg.stuck_min_distance_m
            and hidden(cars_xy[i])
        ]
        budget -= self._move_cars(cars, cars_xy, view, hidden, budget, now_s, movers)
        if self.bubble and budget > 0:
            budget -= self._move_cars(cars, cars_xy, view, appear, budget, now_s, None)
        people = list(self._sim.world.get_actors(self._traffic.walkers))
        people_xy = [_xy(a) for a in people]
        self._check_moved_people(people, people_xy)
        if self.bubble and budget > 0:
            self._keep_people(view, hidden, cars_xy, people, people_xy, budget)
        self.sight_rays += hidden.rays
        self.sight_blocked += hidden.blocked_count

    def _add_ahead_spots(self, eye: Any) -> None:
        """Replace the spots made last time with spots along the road ahead of the driver."""
        n = self._static_spots
        del self._road_spots[n:], self._road_xy[n:], self._road_z[n:]
        cfg = self._cfg
        for w in ahead_road_spots(
            self._town, eye, cfg.recycle_min_m, cfg.recycle_max_m, cfg.ahead_step_m, self._rng
        ):
            loc = w.transform.location
            self._road_spots.append(w.transform)
            self._road_xy.append((loc.x, loc.y))
            self._road_z.append(loc.z)
            self._ground_z[(loc.x, loc.y)] = loc.z

    def _red_light_ahead(self, car: Any) -> bool:
        import carla

        wp = self._town.get_waypoint(car.get_location())
        lights = self._sim.world.get_traffic_lights_from_waypoint(wp, self._cfg.queue_look_m)
        return any(t.state != carla.TrafficLightState.Green for t in lights)

    def _log_stuck(
        self,
        car: Any,
        p: tuple[float, float],
        cars: list[Any],
        cars_xy: list[tuple[float, float]],
        view: DriverView,
    ) -> None:
        """Why does a car stand still? Junction, a car close ahead (a queue), the driver."""
        wp = self._town.get_waypoint(car.get_location())
        yaw = math.radians(car.get_transform().rotation.yaw)
        ahead = [
            math.hypot(q[0] - p[0], q[1] - p[1])
            for q, other in zip(cars_xy, cars, strict=True)
            if other.id != car.id
            and (q[0] - p[0]) * math.cos(yaw) + (q[1] - p[1]) * math.sin(yaw) > 0
        ]
        log.info(
            "stuck car %d (%s) at (%.0f, %.0f): in junction %s, nearest car ahead %.0f m, "
            "driver %.0f m away",
            car.id,
            car.type_id,
            p[0],
            p[1],
            wp.is_junction,
            min(ahead, default=-1.0),
            view.distance(p),
        )

    def _move_cars(
        self,
        cars: list[Any],
        cars_xy: list[tuple[float, float]],
        view: DriverView,
        hidden: Hidden,
        budget: int,
        now_s: float,
        movers: list[int] | None,
    ) -> int:
        """Stuck cars (movers) or, with movers None, cars left far behind. Returns moves."""
        if movers is not None and not movers:
            return 0
        cfg = self._cfg
        moves = plan_recycle(
            cars_xy,
            view,
            self._road_xy,
            cfg.recycle_far_m,
            self._car_ring,
            cfg.recycle_clearance_m,
            budget,
            self._rng,
            hidden,
            movers,
        )
        for actor_i, spot_i in moves:
            self._move_car(cars[actor_i], spot_i, now_s, "car" if movers is None else "stuck car")
            cars_xy[actor_i] = self._road_xy[spot_i]
        return len(moves)

    def _move_car(self, car: Any, spot_i: int, now_s: float, kind: str) -> None:
        """Teleport a Traffic Manager car. Autopilot off and on again, so the TM forgets
        the route it was following at the old place (else the car may stand still or
        steer back towards it), and road height, so it does not drop in."""
        import carla

        spot = self._road_spots[spot_i]
        car.set_autopilot(False, self._port)
        car.set_target_velocity(carla.Vector3D())
        car.set_target_angular_velocity(carla.Vector3D())
        x, y = self._road_xy[spot_i]
        where = carla.Location(x, y, self._road_z[spot_i] + self._cfg.move_lift_m)
        car.set_transform(carla.Transform(where, spot.rotation))
        car.set_autopilot(True, self._port)
        if car.id in self._traffic.cyclists:
            tune_cyclist(self._sim.traffic_manager, car, self._cfg)
        elif car.id in self._traffic.driver:
            tune_driver(self._sim.traffic_manager, car, *self._traffic.driver[car.id])
        self._watch.forget(car.id)
        self._check_cars[car.id] = (self._road_xy[spot_i], now_s + self._cfg.moved_check_s)
        self._count(car.id, kind)

    def _check_moved_cars(
        self, cars: list[Any], cars_xy: list[tuple[float, float]], now_s: float
    ) -> None:
        now = {a.id: p for a, p in zip(cars, cars_xy, strict=True)}
        for car_id, (start, due_s) in list(self._check_cars.items()):
            p = now.get(car_id)
            if p is None:
                del self._check_cars[car_id]
            elif math.hypot(p[0] - start[0], p[1] - start[1]) >= self._cfg.moved_drive_min_m:
                self.cars_driving += 1
                del self._check_cars[car_id]
            elif now_s >= due_s:
                self.cars_standing += 1
                waited_s = now_s - due_s + self._cfg.moved_check_s
                log.info("moved car %d has not driven off after %.0f s", car_id, waited_s)
                del self._check_cars[car_id]

    def _keep_people(
        self,
        view: DriverView,
        hidden: Hidden,
        cars_xy: list[tuple[float, float]],
        people: list[Any],
        people_xy: list[tuple[float, float]],
        budget: int,
    ) -> None:
        """Bubble for people: far walkers and groups come near (hidden), missing walkers
        are added, as far as the round's move budget allows."""
        cfg = self._cfg
        world = self._sim.world
        standing = [list(world.get_actors(g)) for g in self._traffic.groups]
        standing_xy = [_xy(a) for g in standing for a in g]
        taken = people_xy + cars_xy + standing_xy  # clear of everyone, incl. moves this round

        def take() -> tuple[float, float, float] | None:
            ring = self._walker_ring
            spot = self._nav.take(view, ring, taken, cfg.recycle_clearance_m, hidden)
            if spot is not None:
                taken.append(spot[:2])
            return spot

        far = sorted(
            (i for i, p in enumerate(people_xy) if view.distance(p) > cfg.walker_recycle_far_m),
            key=lambda i: -view.distance(people_xy[i]),
        )
        for i in far:
            if budget <= 0 or (spot := take()) is None:
                return
            self._destroy_person(people[i])
            self._spawn_person(spot, "person")
            budget -= 1
        for g, members in enumerate(standing):
            if budget <= 0:
                return
            if not members:
                continue
            if view.distance(_xy(members[0])) > cfg.walker_recycle_far_m:
                if (spot := take()) is None:
                    return
                for m in members:
                    self._sim.actors.destroy(m)
                self._traffic.groups[g] = self._spawn_group(spot, len(members))
                budget -= 1
        missing = cfg.walkers - len(self._traffic.walkers) - len(self._pending_walkers)
        for _ in range(min(missing, budget)):
            if (spot := take()) is None:
                return
            self._spawn_person(spot, "new person")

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

    def _destroy_person(self, walker: Any) -> None:
        """Teleporting a walker (AI stop, move, start) left ~half of them standing
        (2026-12-11); a fresh spawn walks reliably, so far people are replaced."""
        actors = self._sim.actors
        controller = self._sim.world.get_actor(self._controller_of.pop(walker.id, 0))
        if controller is not None:
            controller.stop()
            actors.destroy(controller)
            self._traffic.controllers.remove(controller.id)
        actors.destroy(walker)
        self._traffic.walkers.remove(walker.id)

    def _spawn_person(self, spot: tuple[float, float, float], kind: str) -> None:
        """A new walking person at a navmesh point; its AI is attached next round."""
        import carla

        x, y, z = spot
        bp = self._rng.choice(self._walker_bps)
        if bp.has_attribute("is_invincible"):
            bp.set_attribute("is_invincible", "false")
        where = carla.Transform(carla.Location(x, y, z + self._cfg.walker_spawn_height_m))
        new = self._sim.world.try_spawn_actor(bp, where)
        if new is None:
            self.spawn_failures += 1
            return
        self._sim.actors.add(new)
        self._pending_walkers.append(new.id)
        self._count(new.id, kind)

    def _spawn_group(self, spot: tuple[float, float, float], size: int) -> list[int]:
        import carla

        centre = carla.Location(*spot)
        ids = spawn_group(
            self._sim, self._town, self._walker_bps, centre, size, self._cfg, self._rng
        )
        for i in ids:
            self._count(i, "group")
        return ids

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

    def summary(self) -> str:
        most = max(self.moves_per_actor.values(), default=0)
        return (
            f"moved {self.moved} ("
            + ", ".join(f"{k} {n}" for k, n in self.moved_by_kind.items())
            + f"); most moves of one actor: {most}; "
            f"stuck cars seen {self.stuck_seen} "
            f"(+{self.queued_at_red} only queueing at red); "
            f"moved cars driving off {self.cars_driving}, "
            f"not {self.cars_standing}; moved people walking {self.people_walking}, "
            f"not {self.people_stuck}; failed person spawns {self.spawn_failures}; "
            f"line-of-sight rays {self.sight_rays}, "
            f"hidden behind buildings etc. {self.sight_blocked}; "
            f"cars and bikes within 300 m of the driver: "
            f"average {self._near_sum / max(1, self._near_n):.1f}, "
            f"fewest {self._near_min if self._near_n else 0}"
        )


def _speed_mps(actor: Any) -> float:
    v = actor.get_velocity()
    return math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)


def tune_driver(tm: Any, actor: Any, speed_pct: float, gap_m: float) -> None:
    tm.vehicle_percentage_speed_difference(actor, speed_pct)
    tm.distance_to_leading_vehicle(actor, gap_m)


def tune_cyclist(tm: Any, actor: Any, cfg: TrafficConfig) -> None:
    """Bikes ride slower, keep their lane and stay towards its right edge."""
    tm.vehicle_percentage_speed_difference(actor, cfg.cyclist_speed_difference_pct)
    tm.auto_lane_change(actor, False)
    tm.vehicle_lane_offset(actor, cfg.cyclist_lane_offset_m)


def on_driving_lane(town: Any, x: float, y: float, z: float) -> bool:
    """True if map point (x, y, z) lies on a driving lane (not pavement)."""
    import carla

    wp = town.get_waypoint(
        carla.Location(x, y, z), project_to_road=False, lane_type=carla.LaneType.Driving
    )
    return wp is not None


def _xy(actor: Any) -> tuple[float, float]:
    loc = actor.get_location()
    return (loc.x, loc.y)


def near_navigation_points(
    world: Any,
    view: DriverView,
    ring: SpotRing,
    count: int,
    max_draws: int,
    tick: Callable[[], Any] | None = None,
    tick_every: int = 30,
) -> list[Any]:
    """Up to `count` random pedestrian navmesh points that the ring accepts (near the
    driver). Each draw costs ~10 ms, so the search stops at max_draws. tick steps the
    world every tick_every draws, so a freshly loaded big map keeps streaming its navmesh
    in meanwhile (Town12 right after loading: 1 of 45 found, 2026-12-11)."""
    found: list[Any] = []
    for n in range(max_draws):
        if tick is not None and n and n % tick_every == 0:
            tick()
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


def ahead_road_spots(
    town: Any, where: Any, min_m: float, max_m: float, step_m: float, rng: random.Random
) -> list[Any]:
    """Waypoints (all driving lanes, both directions) along the road ahead of `where`, from
    min_m to max_m, step_m apart, never in a junction. Highways and forest roads have few
    Traffic Manager spawn points (2026-12-15), so the bubble makes its own spots from the
    road itself. Follows one random branch at forks."""
    import carla

    wp = town.get_waypoint(where, project_to_road=True, lane_type=carla.LaneType.Driving)
    if wp is None:
        return []
    found: list[Any] = []
    d = min_m
    while d <= max_m:
        ahead = wp.next(d)
        if ahead:
            w = rng.choice(ahead)
            if not w.is_junction:
                found.append(w)
                for getter in ("get_left_lane", "get_right_lane"):
                    lane = getattr(w, getter)()
                    for _ in range(3):  # up to three lanes each side
                        if lane is None or lane.lane_type != carla.LaneType.Driving:
                            break
                        found.append(lane)
                        lane = getattr(lane, getter)()
        d += step_m
    return found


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
