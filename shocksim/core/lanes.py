"""Cars driving on a lane network (no CARLA).

Every car has a place along its lane, a speed and a planned route, and follows the IDM. It
reacts to whatever is ahead on its route: other cars, the participant's car, red lights,
bends, lower speed limits and junctions. sim/ turns lane places into CARLA transforms.

Junction rule: before a car enters a lane that others cross, it must hold that lane. First
come, first served; a car gets it only if no crossing lane is in use and there is room to
leave the junction again. The participant always goes first.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from ..config import TrafficModelConfig
from .idm import IdmParams, acceleration
from .lane_graph import LaneGraph

STOP_MARGIN = 1.2  # brake this much harder than strictly needed for a stop line...
STOP_EXTRA_MPS2 = 0.2  # ...plus this, so the last bit of speed goes too
SAME_WAY = 0.7  # cosine: pointing within about 45 degrees of the lane


@dataclass(frozen=True)
class DriveParams:
    """How cars read the road ahead (config: traffic_model)."""

    lookahead_min_m: float  # cars always look and plan at least this far
    slow_down_mps2: float  # gentle braking before bends and lower limits
    must_stop_brake_mps2: float  # a light turning red is ignored if stopping needs more
    crawl_mps: float  # slower than this counts as standing
    participant_claim_s: float  # the participant this close to a junction goes first
    participant_claim_m: float  # ...or this near, also when standing
    participant_patience_s: float  # standing longer than this: traffic may go again


@dataclass
class Lane:
    id: int
    length_m: float
    speed_limit_mps: float
    successors: list[int] = field(default_factory=list)
    closed: bool = False  # red light at the end of this lane
    conflicts: set[int] = field(default_factory=set)
    split_clear_m: dict[int, float] = field(default_factory=dict)
    slow_points: list[tuple[float, float]] = field(default_factory=list)  # (s, max speed)


@dataclass
class Car:
    id: int
    lane: int
    s_m: float  # distance from the start of its lane to its FRONT bumper
    speed_mps: float
    length_m: float
    route: list[int] = field(default_factory=list)  # lanes chosen to follow, next first
    driven: bool = False  # True: a real car in CARLA; place() moves it, step() only advises
    accel_mps2: float = 0.0  # what the driver model wants now
    trail: list[int] = field(default_factory=list)  # lanes just left, latest first
    waiting_s: float = 0.0  # time spent waiting to enter a junction


@dataclass(frozen=True)
class Obstacle:
    """Something the model does not drive: the participant, an event car, a person on the road.
    List it once for every lane it is on."""

    lane: int
    s_m: float  # its front
    speed_mps: float
    length_m: float
    participant: bool = False


@dataclass(frozen=True)
class _Body:
    front_m: float
    tail_m: float
    speed_mps: float
    car_id: int | None


def obstacles_from_pose(
    graph: LaneGraph,
    x: float,
    y: float,
    yaw_deg: float,
    speed_mps: float,
    length_m: float,
    reach_m: float,
    participant: bool = False,
) -> list[Obstacle]:
    """A car we do not drive, listed on every lane its body touches, whichever way it points
    (turning, changing lanes, on the wrong side). It has the right of way only along lanes it
    really follows."""
    return [
        Obstacle(
            t.lane,
            t.front_m,
            max(0.0, speed_mps * t.along),
            t.front_m - t.tail_m,
            participant and t.along > SAME_WAY,
        )
        for t in graph.touched(x, y, yaw_deg, length_m, reach_m)
    ]


class LaneNetwork:
    def __init__(
        self, lanes: list[Lane], params: IdmParams, drive: DriveParams, rng: random.Random
    ) -> None:
        self.lanes = {ln.id: ln for ln in lanes}
        self.params = params
        self.drive = drive
        self.cars: dict[int, Car] = {}
        self.obstacles: list[Obstacle] = []
        self._seed = rng.getrandbits(32)
        self._rngs: dict[int, random.Random] = {}
        self._held: dict[int, set[int]] = {}  # lane -> cars allowed on it (crossed lanes only)
        self._on: dict[int, list[_Body]] = {}
        self._participant_still_s = 0.0

    @classmethod
    def from_graph(
        cls, graph: LaneGraph, cfg: TrafficModelConfig, rng: random.Random
    ) -> LaneNetwork:
        lanes = [
            Lane(
                r.id,
                r.path.length_m,
                r.speed_limit_mps,
                list(r.successors),
                conflicts=set(r.conflicts),
                split_clear_m=dict(r.split_clear_m),
                slow_points=[
                    p
                    for p in r.path.curve_speeds(cfg.max_side_accel_mps2, cfg.bend_span_m)
                    if p[1] < r.speed_limit_mps
                ],
            )
            for r in graph.lanes.values()
        ]
        follow = IdmParams(
            cfg.min_gap_m, cfg.time_gap_s, cfg.max_accel_mps2, cfg.comfort_brake_mps2
        )
        drive = DriveParams(
            cfg.lookahead_min_m,
            cfg.slow_down_mps2,
            cfg.must_stop_brake_mps2,
            cfg.crawl_mps,
            cfg.participant_claim_s,
            cfg.participant_claim_m,
            cfg.participant_patience_s,
        )
        return cls(lanes, follow, drive, rng)

    # --- cars in and out -------------------------------------------------------------

    def add(self, car: Car) -> None:
        # A random stream per car: what one car does never changes another car's choices.
        self._rngs[car.id] = random.Random(f"{self._seed}-{car.id}")
        self.cars[car.id] = car
        if self.lanes[car.lane].conflicts:
            self._held.setdefault(car.lane, set()).add(car.id)

    def remove(self, car_id: int) -> None:
        self.cars.pop(car_id, None)
        self._rngs.pop(car_id, None)
        for holders in self._held.values():
            holders.discard(car_id)

    def place(self, car_id: int, s_m: float, speed_mps: float) -> bool:
        """Tell the model where a driven car really is (s may run past its lane's end).
        False = it reached the end of the road and was removed."""
        car = self.cars[car_id]
        car.s_m, car.speed_mps = s_m, speed_mps
        return self._cross_lane_ends(car)

    # --- one step --------------------------------------------------------------------

    def step(self, dt_s: float, on_leave: Callable[[Car], None] | None = None) -> None:
        for car in self.cars.values():
            self._plan(car)
        self._on = self._bodies()
        self._hand_out_junctions(dt_s)
        for car in self.cars.values():  # everyone decides first, then everyone moves
            car.accel_mps2 = self._decide(car)
        for car in list(self.cars.values()):
            if car.driven:
                continue
            new_speed = max(0.0, car.speed_mps + car.accel_mps2 * dt_s)
            car.s_m += 0.5 * (car.speed_mps + new_speed) * dt_s
            car.speed_mps = new_speed
            if not self._cross_lane_ends(car) and on_leave:
                on_leave(car)

    def _look_m(self, car: Car) -> float:
        braking = car.speed_mps**2 / (2 * self.drive.slow_down_mps2)
        return self.drive.lookahead_min_m + braking

    def _plan(self, car: Car) -> None:
        """Choose turns as far ahead as the car looks, so what it sees is where it goes."""
        reach = self.lanes[car.lane].length_m - car.s_m
        for lane_id in car.route:
            reach += self.lanes[lane_id].length_m
        last = car.route[-1] if car.route else car.lane
        # one stretch further than it looks: room behind a junction must be known too
        while (
            reach < self._look_m(car) + self.drive.lookahead_min_m and self.lanes[last].successors
        ):
            last = self._rngs[car.id].choice(self.lanes[last].successors)
            car.route.append(last)
            reach += self.lanes[last].length_m

    def _cross_lane_ends(self, car: Car) -> bool:
        while car.s_m > self.lanes[car.lane].length_m:
            if not car.route:
                if not self.lanes[car.lane].successors:
                    self.remove(car.id)
                    return False
                car.route.append(self._rngs[car.id].choice(self.lanes[car.lane].successors))
            car.s_m -= self.lanes[car.lane].length_m
            car.trail.insert(0, car.lane)
            car.lane = car.route.pop(0)
        covered, keep = car.s_m, 0
        while keep < len(car.trail) and covered < car.length_m:
            covered += self.lanes[car.trail[keep]].length_m
            keep += 1
        for left in car.trail[keep:]:
            if left != car.lane and left not in car.route:
                self._held.get(left, set()).discard(car.id)
        del car.trail[keep:]
        return True

    def _bodies(self) -> dict[int, list[_Body]]:
        """Who is on each lane; a car half way into the next lane is on both."""
        out: dict[int, list[_Body]] = {}
        for car in self.cars.values():
            front = car.s_m
            out.setdefault(car.lane, []).append(
                _Body(front, front - car.length_m, car.speed_mps, car.id)
            )
            for lane_id in car.trail:
                front += self.lanes[lane_id].length_m
                out.setdefault(lane_id, []).append(
                    _Body(front, front - car.length_m, car.speed_mps, car.id)
                )
        for o in self.obstacles:
            out.setdefault(o.lane, []).append(_Body(o.s_m, o.s_m - o.length_m, o.speed_mps, None))
        return out

    # --- what is ahead ---------------------------------------------------------------

    def _nearest_body(self, car: Car, lane_id: int, own_s: float | None) -> _Body | None:
        """The first body on a lane; own_s: only what is in front of this place."""
        best: _Body | None = None
        lane = self.lanes[lane_id]
        groups = [(self._on.get(lane_id, ()), math.inf)]
        groups += [(self._on.get(t, ()), clear) for t, clear in lane.split_clear_m.items()]
        for bodies, clear_m in groups:
            for b in bodies:
                if b.car_id == car.id or b.tail_m >= clear_m:
                    continue
                if own_s is not None:
                    tie = b.front_m == own_s and (b.car_id is None or b.car_id < car.id)
                    if b.front_m < own_s or (b.front_m == own_s and not tie):
                        continue
                if best is None or b.tail_m < best.tail_m:
                    best = b
        return best

    def _decide(self, car: Car) -> float:
        """The lowest of: road speed, car in front, stop line. All are looked for over the
        whole view, so nothing pops up when the car in front moves out of the way."""
        look = self._look_m(car)
        wanted = self.lanes[car.lane].speed_limit_mps
        start = -car.s_m  # from the car's front to the start of the lane looked at
        ahead: tuple[float, float] | None = None  # gap and speed of the car in front
        stop_m: float | None = None
        lanes_ahead = [car.lane, *car.route]
        for n, lane_id in enumerate(lanes_ahead):
            if start > look:
                break
            lane = self.lanes[lane_id]
            if n > 0:
                wanted = min(wanted, self._speed_for(lane.speed_limit_mps, start))
            for s, limit in lane.slow_points:
                if start + s >= 0:
                    wanted = min(wanted, self._speed_for(limit, start + s))
            if ahead is None:
                body = self._nearest_body(car, lane_id, car.s_m if n == 0 else None)
                if body is not None:
                    ahead = start + body.tail_m, body.speed_mps
            start += lane.length_m
            following = lanes_ahead[n + 1] if n + 1 < len(lanes_ahead) else None
            red = lane.closed and self._can_stop(car, start)
            if stop_m is None and (
                red or (following is not None and not self._may_enter(car, following))
            ):
                stop_m = start
        accel = self._follow(car, wanted, None, 0.0)
        if ahead is not None:
            accel = min(accel, self._follow(car, wanted, *ahead))
        if stop_m is not None:
            accel = min(accel, self._stop_at(car, wanted, stop_m))
        return accel

    def _speed_for(self, limit_mps: float, dist_m: float) -> float:
        """Fastest speed now from which gentle braking reaches limit_mps in dist_m."""
        return math.sqrt(limit_mps**2 + 2 * self.drive.slow_down_mps2 * max(dist_m, 0.0))

    def _follow(self, car: Car, wanted: float, gap: float | None, lead_mps: float) -> float:
        return acceleration(self.params, car.speed_mps, wanted, gap, lead_mps)

    def _stop_at(self, car: Car, wanted: float, dist_m: float) -> float:
        """Braking for a stop line. A line does not move, so the IDM's extra caution towards
        a car in front is not needed: never much harder than what stops the car in time."""
        to_go = max(dist_m - self.params.min_gap_m / 2, 0.1)
        needed = car.speed_mps**2 / (2 * to_go)
        return max(self._follow(car, wanted, dist_m, 0.0), -STOP_MARGIN * needed - STOP_EXTRA_MPS2)

    def _can_stop(self, car: Car, dist_m: float) -> bool:
        return car.speed_mps**2 <= 2 * self.drive.must_stop_brake_mps2 * max(dist_m, 0.0)

    # --- junctions -------------------------------------------------------------------

    def _may_enter(self, car: Car, lane_id: int) -> bool:
        return not self.lanes[lane_id].conflicts or car.id in self._held.get(lane_id, ())

    def _hand_out_junctions(self, dt_s: float) -> None:
        moving = any(o.participant and o.speed_mps >= self.drive.crawl_mps for o in self.obstacles)
        self._participant_still_s = 0.0 if moving else self._participant_still_s + dt_s
        claimed = self._participant_claims()
        self._take_back(claimed)
        asking = []
        for car in self.cars.values():
            ask = self._request(car)
            if ask is None:
                car.waiting_s = 0.0
                continue
            if car.speed_mps < self.drive.crawl_mps:
                car.waiting_s += dt_s
            asking.append((-car.waiting_s, ask[1] / max(car.speed_mps, 1.0), car.id, ask))
        patient: set[int] = set()  # lanes a standing car waits for: nobody new may cross them
        for _, _, car_id, (lanes, dist_m) in sorted(asking, key=lambda a: a[:3]):
            car = self.cars[car_id]
            crossing = set().union(*(self.lanes[i].conflicts for i in lanes))
            busy = crossing & claimed or any(
                holder != car_id for i in crossing for holder in self._held.get(i, ())
            )
            occupied = self._obstacle_on(crossing)
            # Cannot stop comfortably any more: go, unless something really stands there.
            too_late = not self._can_stop(car, dist_m) and not occupied
            if not self._room_after(car, lanes) and not too_late:
                continue
            if too_late or not (busy or occupied or crossing & patient):
                for i in lanes:
                    self._held.setdefault(i, set()).add(car_id)
            elif car.waiting_s > 0:
                patient |= set(lanes)

    def _obstacle_on(self, lanes: set[int]) -> bool:
        return any(
            b.car_id is None and b.tail_m <= self.lanes[i].length_m and b.front_m >= 0
            for i in lanes
            for b in self._on.get(i, ())
        )

    def _take_back(self, claimed: set[int]) -> None:
        """A reservation ends when its reason does: the light turned red, or the participant
        is coming, or the car in front lost its own. Lanes the car is already on stay its own."""
        held_by: dict[int, set[int]] = {}
        for lane_id, holders in self._held.items():
            for car_id in holders:
                held_by.setdefault(car_id, set()).add(lane_id)
        for car_id, held in held_by.items():
            car = self.cars[car_id]
            later = [i for i in car.route if i in held]
            if not later:
                continue
            inside = car.lane in held or bool(held & set(car.trail))
            before = [car.lane, *car.route[: car.route.index(later[0])]]
            dist = sum(self.lanes[i].length_m for i in before) - car.s_m
            red = any(self.lanes[i].closed for i in before)
            crossing = set().union(*(self.lanes[i].conflicts for i in later))
            stop = (red or crossing & claimed) and not inside and self._can_stop(car, dist)
            # The one in front must wait: then so do we, or it could never get its turn.
            behind = any(self._queued_behind(car, i) for i in before)
            if stop or behind or self._obstacle_on(crossing):
                for lane_id in later:
                    if lane_id not in (car.lane, *car.trail):
                        self._held[lane_id].discard(car_id)

    def _request(self, car: Car) -> tuple[list[int], float] | None:
        """The next crossed lanes this car needs (all of one junction) and the distance to
        them; None if there is nothing to ask for, or a red light comes first."""
        dist = self.lanes[car.lane].length_m - car.s_m
        before = car.lane
        for n, lane_id in enumerate(car.route):
            if dist > self._look_m(car):
                return None
            if self.lanes[before].closed and self._can_stop(car, dist):
                return None
            if self._queued_behind(car, before):
                return None
            if not self._may_enter(car, lane_id):
                return self._junction_lanes(car, n), dist
            dist += self.lanes[lane_id].length_m
            before = lane_id
        return None

    def _queued_behind(self, car: Car, lane_id: int) -> bool:
        """Is someone ahead on this lane who may not enter the junction yet? Then that one
        goes first: a reservation held from behind a waiting car blocks the junction for
        everybody."""
        end = self.lanes[lane_id].length_m
        own = car.s_m if lane_id == car.lane else None
        for b in self._on.get(lane_id, ()):
            if b.car_id == car.id or (own is not None and b.front_m <= own):
                continue
            if b.car_id is None:
                if b.front_m <= end:
                    return True
            elif self._still_needs_permission(self.cars[b.car_id]):
                return True
        return False

    def _still_needs_permission(self, car: Car) -> bool:
        """Does the car lack any crossed lane of the junction right in front of it?"""
        need = car.length_m + 2 * self.params.min_gap_m
        link_m = 0.0
        for lane_id in car.route:
            if self.lanes[lane_id].conflicts:
                if not self._may_enter(car, lane_id):
                    return True
                link_m = 0.0
            else:
                link_m += self.lanes[lane_id].length_m
                if link_m >= need:
                    return False
        return False

    def _junction_lanes(self, car: Car, n: int) -> list[int]:
        """The crossed lanes from car.route[n] on, taken in one go. A link too short to wait
        on belongs to the junction, and so do the crossed lanes behind it."""
        need = car.length_m + 2 * self.params.min_gap_m
        lanes, link_m = [car.route[n]], 0.0
        for lane_id in car.route[n + 1 :]:
            if self.lanes[lane_id].conflicts:
                lanes.append(lane_id)
                link_m = 0.0
                continue
            link_m += self.lanes[lane_id].length_m
            if link_m >= need:
                break
        return lanes

    def explain(self, car: Car) -> str:
        """Why this car is not entering the next junction (for tools and debugging)."""
        ask = self._request(car)
        if ask is None:
            return "traffic ahead or a red light"
        lanes, dist_m = ask
        crossing = set().union(*(self.lanes[i].conflicts for i in lanes))
        holders = {i: sorted(self._held[i]) for i in sorted(crossing) if self._held.get(i)}
        room = self._room_after(car, lanes)
        return f"lanes {lanes} in {dist_m:.1f} m, held across: {holders}, room behind: {room}"

    def _room_after(self, car: Car, lanes: list[int]) -> bool:
        """Do not block the junction: is there room for the car behind it? The road up to the
        first standing car or the next junction, less what cars already on their way need."""
        gap = self.params.min_gap_m
        need = car.length_m + gap
        enough = self.drive.lookahead_min_m
        free, link = 0.0, []
        for lane_id in car.route[car.route.index(lanes[-1]) + 1 :]:
            if self.lanes[lane_id].conflicts:
                break
            standing = [
                b.tail_m
                for b in self._on.get(lane_id, ())
                if b.car_id != car.id and b.speed_mps < self.drive.crawl_mps
            ]
            link.append(lane_id)
            if standing:
                free += min(standing)
                break
            free += self.lanes[lane_id].length_m
            if free >= enough:
                break
        else:
            return True  # the road ends or is not planned further: nothing known in the way
        if not link:
            return True
        coming = {h for i in lanes for h in self._held.get(i, ()) if link[0] in self.cars[h].route}
        coming |= {
            b.car_id
            for i in link
            for b in self._on.get(i, ())
            if b.car_id is not None and b.speed_mps >= self.drive.crawl_mps
        }
        coming.discard(car.id)
        return free - sum(self.cars[c].length_m + gap for c in coming) >= need

    def _participant_claims(self) -> set[int]:
        """Junction lanes the participant may use next. We do not know the turn, so all of
        them; a red light for the participant means no claim."""
        out: set[int] = set()
        for o in self.obstacles:
            if not o.participant:
                continue
            if self._participant_still_s > self.drive.participant_patience_s:
                continue  # parked, or letting others go
            reach = max(
                o.speed_mps * self.drive.participant_claim_s, self.drive.participant_claim_m
            )
            todo = [(o.lane, self.lanes[o.lane].length_m - o.s_m)]
            while todo:
                lane_id, to_end = todo.pop()
                if self.lanes[lane_id].conflicts:
                    out.add(lane_id)
                if to_end <= reach and not self.lanes[lane_id].closed:
                    for nxt in self.lanes[lane_id].successors:
                        todo.append((nxt, to_end + self.lanes[nxt].length_m))
        return out
