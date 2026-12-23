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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.core.idm import IdmParams  # noqa: E402
from shocksim.core.lanes import Car, DriveParams, LaneNetwork  # noqa: E402
from shocksim.sim.lane_map import build_lane_graph  # noqa: E402

DT_S = 1 / 30
CAR_M = 4.6


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("xodr", type=Path)
    ap.add_argument("--cars", type=int, default=80)
    ap.add_argument("--seconds", type=float, default=300.0)
    ap.add_argument("--area-m", type=float, default=400.0, help="start cars within this radius")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import carla

    t0 = time.perf_counter()
    graph = build_lane_graph(
        carla.Map("offline", args.xodr.read_text(encoding="utf-8")), 13.9, 2.0, 2.5
    )
    print(f"map ready in {time.perf_counter() - t0:.1f} s")
    rng = random.Random(args.seed)
    net = LaneNetwork.from_graph(
        graph,
        IdmParams(2.0, 1.4, 1.5, 2.0),
        DriveParams(40.0, 1.2, 4.0, 0.5, 4.0),
        rng,
        max_side_accel_mps2=2.0,
        bend_span_m=6.0,
    )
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
    started, left = len(net.cars), 0
    overlaps: Counter[str] = Counter()
    hard = 0
    still: Counter[int] = Counter()
    longest: Counter[int] = Counter()
    spent = 0.0
    steps = int(args.seconds / DT_S)
    for k in range(steps):
        t0 = time.perf_counter()
        net.step(DT_S)
        spent += time.perf_counter() - t0
        for c in net.cars.values():
            hard += c.accel_mps2 < -4.0
            still[c.id] = still[c.id] + 1 if c.speed_mps < 0.5 else 0
            longest[c.id] = max(longest[c.id], still[c.id])
        if k % 10 == 0:
            overlaps.update(_overlaps(net, graph))
    left = started - len(net.cars)
    worst = [round(v * DT_S) for _, v in longest.most_common(5)]
    print(f"cars {started}, drove off the map {left}, model {1000 * spent / steps:.2f} ms/step")
    print(f"overlapping pairs {len(overlaps)}: {overlaps.most_common(5)}")
    print(f"car-steps braking over 4 m/s2: {hard}; longest standing times {worst} s")
    stuck = [c for c in net.cars.values() if still[c.id] * DT_S > 60]
    for c in stuck[:25]:
        print(f"  stuck: car {c.id} lane {c.lane} s {c.s_m:.1f} route {c.route[:3]}")
        print(f"    waits for: {net.explain(c)}")
    return 0


def _overlaps(net: LaneNetwork, graph: object) -> list[str]:
    """Pairs whose middles are closer than a car's width: they are inside each other."""
    mids = []
    for c in net.cars.values():
        lane, s = c.lane, c.s_m - CAR_M / 2
        for old in c.trail:
            if s >= 0:
                break
            lane, s = old, s + net.lanes[old].length_m
        p = graph.lanes[lane].path.pose(s)  # type: ignore[attr-defined]
        mids.append((c.id, p.x, p.y, p.z, lane))
    return [
        f"{a[0]}/{b[0]} on {a[4]},{b[4]}"
        for i, a in enumerate(mids)
        for b in mids[i + 1 :]
        if abs(a[1] - b[1]) < 1.8
        and abs(a[2] - b[2]) < 1.8
        and math.hypot(a[1] - b[1], a[2] - b[2]) < 1.8
        and abs(a[3] - b[3]) < 3
    ]


if __name__ == "__main__":
    raise SystemExit(main())
