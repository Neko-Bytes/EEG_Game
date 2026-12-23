"""Stress test of the traffic model on a real road map, without CARLA running.

    python tools/lane_sim.py path/to/map.xodr --cars 80 --seconds 300

Counts overlapping cars, jams and hard braking, and times the model per step.
"""

from __future__ import annotations

import argparse
import logging
import math
import random
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402
from shocksim.core.lane_graph import LaneGraph  # noqa: E402
from shocksim.core.lanes import Car, LaneNetwork, Obstacle, obstacles_from_pose  # noqa: E402
from shocksim.sim.lane_map import build_lane_graph  # noqa: E402

DT_S = 1 / 30
CAR_M = 4.6
BODY_RADIUS_M = 0.85
LANE_REACH_M = 1.8  # half a car plus half a car
GREEN_S, ALL_RED_S = 15.0, 3.0
SETTLE_S = 15.0  # cars start at random places and speeds; judged after this


class Lights:
    """Two-phase lights at every junction with three or more ways in: streets pointing the same
    way (or opposite) are green together, then all red, then the others."""

    def __init__(self, net: LaneNetwork, graph: LaneGraph) -> None:
        self._net = net
        ways_in: dict[int, set[int]] = {}
        for lane in graph.lanes.values():
            for nxt in lane.successors:
                junction = graph.lanes[nxt].junction
                if lane.junction is None and junction is not None:
                    ways_in.setdefault(junction, set()).add(lane.id)
        self.junctions = []
        for junction, ids in ways_in.items():
            if len(ids) < 3:
                continue
            yaw = {i: graph.lanes[i].path.pose(graph.lanes[i].path.length_m).yaw_deg for i in ids}
            first = yaw[min(ids)]
            same = {i for i in ids if abs(math.cos(math.radians(yaw[i] - first))) > 0.7}
            self.junctions.append((junction % 17, same, ids - same))

    def step(self, t_s: float) -> None:
        for shift, a, b in self.junctions:
            phase = (t_s + shift) % (2 * (GREEN_S + ALL_RED_S))
            for ids, start in ((a, 0.0), (b, GREEN_S + ALL_RED_S)):
                for i in ids:
                    self._net.lanes[i].closed = not start <= phase < start + GREEN_S


class Ghost:
    """A participant who keeps distance and stops at red but never yields at a junction."""

    def __init__(self, net: LaneNetwork, graph: LaneGraph, start: tuple[int, float]) -> None:
        self._net, self._graph = net, graph
        lanes = [replace(ln, conflicts=set()) for ln in net.lanes.values()]
        self._own = LaneNetwork(lanes, net.params, net.drive, random.Random(99))
        self._own.add(Car(0, start[0], start[1], 5.0, CAR_M))
        self.alive = True

    def step(self) -> None:
        own = self._own
        for i, lane in self._net.lanes.items():
            own.lanes[i].closed = lane.closed
        own.obstacles = [
            o
            for c in self._net.cars.values()
            for o in [Obstacle(c.lane, c.s_m, c.speed_mps, CAR_M)]
        ]
        for c in self._net.cars.values():
            front = c.s_m
            for old in c.trail:
                front += self._net.lanes[old].length_m
                own.obstacles.append(Obstacle(old, front, c.speed_mps, CAR_M))
        own.step(DT_S)
        self.alive = 0 in own.cars
        if self.alive:
            me = own.cars[0]
            x, y, _ = _dots(own, self._graph, me)[1]
            yaw = self._graph.lanes[me.lane].path.pose(me.s_m).yaw_deg
            self._net.obstacles = obstacles_from_pose(
                self._graph, x, y, yaw, me.speed_mps, CAR_M, LANE_REACH_M, participant=True
            )
        else:
            self._net.obstacles = []

    def hits(self) -> list[str]:
        if not self.alive:
            return []
        me = self._own.cars[0]
        mine = _dots(self._own, self._graph, me)
        return [
            f"{c.id} on {c.lane} (participant on {me.lane})"
            for c in self._net.cars.values()
            if _touching(mine, _dots(self._net, self._graph, c))
        ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("xodr", type=Path)
    ap.add_argument("--cars", type=int, default=80)
    ap.add_argument("--seconds", type=float, default=300.0)
    ap.add_argument("--area-m", type=float, default=400.0, help="start cars within this radius")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--lights", action="store_true", help="cycling lights at junctions")
    ap.add_argument("--participant", action="store_true", help="add one who never yields")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import carla

    t0 = time.perf_counter()
    cfg = load_config().session.traffic_model
    graph = build_lane_graph(carla.Map("offline", args.xodr.read_text(encoding="utf-8")), cfg)
    print(f"map ready in {time.perf_counter() - t0:.1f} s")
    rng = random.Random(args.seed)
    net = LaneNetwork.from_graph(graph, cfg, rng)
    lanes = [ln for ln in graph.lanes.values() if ln.junction is None and ln.path.length_m > 40]
    hub = rng.choice(lanes).path.pose(0)
    near = [
        (ln.id, s)
        for ln in lanes
        for s in range(8, int(ln.path.length_m) - 25, 15)
        if math.dist((hub.x, hub.y), (ln.path.pose(s).x, ln.path.pose(s).y)) < args.area_m
    ]
    rng.shuffle(near)
    for n, (lane, s) in enumerate(near[: args.cars]):
        net.add(Car(n, lane, float(s), 5.0, CAR_M))
    lights = Lights(net, graph) if args.lights else None
    ghost = Ghost(net, graph, (near[-1][0], float(near[-1][1]))) if args.participant else None
    hits: Counter[str] = Counter()
    met = 0.0
    worst_brake = 0.0
    if lights:
        print(f"{len(lights.junctions)} junctions with lights")
    started, left = len(net.cars), 0
    overlaps: Counter[str] = Counter()
    hard: Counter[str] = Counter()
    still: Counter[int] = Counter()
    longest: Counter[int] = Counter()
    spent = 0.0
    steps = int(args.seconds / DT_S)
    for k in range(steps):
        if lights:
            lights.step(k * DT_S)
        if ghost and ghost.alive:
            ghost.step()
            met += DT_S
            if k * DT_S > SETTLE_S:
                hits.update(ghost.hits())
        t0 = time.perf_counter()
        net.step(DT_S)
        spent += time.perf_counter() - t0
        for c in net.cars.values():
            if c.accel_mps2 < -4.0 and c.speed_mps > 0.5 and k * DT_S > SETTLE_S:
                hard[f"car {c.id} on {c.lane}"] += 1
                worst_brake = min(worst_brake, c.accel_mps2)
            still[c.id] = still[c.id] + 1 if c.speed_mps < 0.5 else 0
            longest[c.id] = max(longest[c.id], still[c.id])
        if k % 10 == 0 and k * DT_S > SETTLE_S:
            overlaps.update(_overlaps(net, graph))
    left = started - len(net.cars)
    worst = [round(v * DT_S) for _, v in longest.most_common(5)]
    print(f"cars {started}, drove off the map {left}, model {1000 * spent / steps:.2f} ms/step")
    print(f"overlapping pairs {len(overlaps)}: {overlaps.most_common(5)}")
    print(
        f"moving car-steps braking over 4 m/s2: {hard.total()}, "
        f"worst {worst_brake:.1f}, {hard.most_common(4)}"
    )
    print(f"longest standing times {worst} s")
    if ghost:
        print(f"participant drove {met:.0f} s; touched cars: {len(hits)} {hits.most_common(5)}")
    stuck = [c for c in net.cars.values() if still[c.id] * DT_S > 60]
    for c in stuck[:25]:
        print(f"  stuck: car {c.id} lane {c.lane} s {c.s_m:.1f} route {c.route[:3]}")
        print(f"    waits for: {net.explain(c)}")
    return 0


def _dots(net: LaneNetwork, graph: LaneGraph, c: Car) -> list[tuple[float, float, float]]:
    """A car's body as three circles along its length: front, middle, back."""
    dots = []
    for back in (0.9, CAR_M / 2, CAR_M - 0.9):
        lane, s = c.lane, c.s_m - back
        for old in c.trail:
            if s >= 0:
                break
            lane, s = old, s + net.lanes[old].length_m
        p = graph.lanes[lane].path.pose(s)
        dots.append((p.x, p.y, p.z))
    return dots


def _touching(a: list[tuple[float, float, float]], b: list[tuple[float, float, float]]) -> bool:
    if math.dist(a[1], b[1]) > 2 * CAR_M:
        return False
    return any(math.dist(p, q) < 2 * BODY_RADIUS_M for p in a for q in b)


def _overlaps(net: LaneNetwork, graph: LaneGraph) -> list[str]:
    bodies = [(c, _dots(net, graph, c)) for c in net.cars.values()]
    return [
        f"{a.id}/{b.id} on {a.lane},{b.lane}"
        for i, (a, da) in enumerate(bodies)
        for b, db in bodies[i + 1 :]
        if _touching(da, db)
    ]


if __name__ == "__main__":
    raise SystemExit(main())
