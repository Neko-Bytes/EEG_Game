"""Where do cars stand still, and why? Spawns TM traffic and tallies still cars.

    python tools/traffic_probe.py --map Town10HD_Opt --seconds 150 --vehicles 40 [--fix]

Prints, per still period (>= 3 s): in junction or not, light state, distance to the stop
line, and the nearest car ahead. Used to check traffic fixes (2026-12-15).
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    import carla

    p = argparse.ArgumentParser()
    p.add_argument("--map", default="Town10HD_Opt")
    p.add_argument("--seconds", type=float, default=150)
    p.add_argument("--vehicles", type=int, default=40)
    p.add_argument("--fix", action="store_true", help="apply shocksim.sim.traffic_rules")
    a = p.parse_args()
    client = carla.Client("localhost", 2000)
    client.set_timeout(120)
    world = client.load_world(a.map)
    tm = client.get_trafficmanager(8000)
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(1)
    tm.global_percentage_speed_difference(10)
    tm.set_global_distance_to_leading_vehicle(2.5)
    s = world.get_settings()
    s.synchronous_mode = True
    s.fixed_delta_seconds = 1 / 20
    s.no_rendering_mode = True
    world.apply_settings(s)
    town = world.get_map()
    rng = random.Random(1)
    pts = [q for q in town.get_spawn_points() if not town.get_waypoint(q.location).is_junction]
    rng.shuffle(pts)
    bps = [
        b
        for b in world.get_blueprint_library().filter("vehicle.*")
        if int(b.get_attribute("number_of_wheels")) == 4
        and not any(x in b.id for x in ("ambulance", "firetruck", "dodgecop"))
    ]
    cars = []
    for q in pts[: a.vehicles]:
        c = world.try_spawn_actor(rng.choice(bps), q)
        if c:
            c.set_autopilot(True, tm.get_port())
            cars.append(c)
    print("cars", len(cars))
    rules = None
    if a.fix:
        from shocksim.config import load_config
        from shocksim.sim.traffic_rules import JunctionClearer

        rules = JunctionClearer(world, town, tm, load_config().session.traffic)
    still: dict[int, float] = {}
    reported: set[int] = set()
    tally = {"junction_red": 0, "junction_green": 0, "before_light": 0, "queue": 0, "other": 0}
    n = int(a.seconds * 20)
    try:
        for i in range(n):
            world.tick()
            t = i / 20
            if rules and i % 5 == 0:
                rules.step([c.id for c in cars], t)
            for c in cars:
                v = c.get_velocity()
                sp = math.hypot(v.x, v.y)
                if sp > 0.3:
                    still.pop(c.id, None)
                    reported.discard(c.id)
                    continue
                still.setdefault(c.id, t)
                if t - still[c.id] < 3 or c.id in reported:
                    continue
                reported.add(c.id)
                loc = c.get_location()
                wp = town.get_waypoint(loc)
                tl = c.get_traffic_light()
                st = str(tl.state) if tl else "none"
                dist = -1.0
                if tl:
                    dist = min(
                        (loc.distance(w.transform.location) for w in tl.get_stop_waypoints()),
                        default=-1.0,
                    )
                yaw = math.radians(c.get_transform().rotation.yaw)
                ahead = min(
                    (
                        loc.distance(o.get_location())
                        for o in cars
                        if o.id != c.id
                        and (o.get_location().x - loc.x) * math.cos(yaw)
                        + (o.get_location().y - loc.y) * math.sin(yaw)
                        > 0
                        and loc.distance(o.get_location()) < 40
                    ),
                    default=-1.0,
                )
                if wp.is_junction and st != "none" and "Green" not in st:
                    k = "junction_red"
                elif wp.is_junction and "Green" in st:
                    k = "junction_green"
                elif tl and 0 <= ahead < 0 or (tl and ahead < 0 and "Green" not in st):
                    k = "before_light"
                elif ahead >= 0:
                    k = "queue"
                else:
                    k = "other"
                tally[k] += 1
                print(
                    f"t={t:5.0f}s car {c.id} junction={wp.is_junction} light={st} "
                    f"stop_line={dist:5.1f}m ahead={ahead:5.1f}m -> {k}"
                )
    finally:
        client.apply_batch([carla.command.DestroyActor(c.id) for c in cars])
        s.synchronous_mode = False
        s.no_rendering_mode = False
        world.apply_settings(s)
        tm.set_synchronous_mode(False)
    print("TALLY", tally, "holds", rules.holds if rules else 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
