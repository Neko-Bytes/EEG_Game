"""PC checks for the traffic rebuild: three quick tests, one report in logs/traffic_spike.log.

    python tools/traffic_spike.py          (or double-click Traffic Spike.bat)

1. lights:    can one light be frozen and set from Python, and does it report stop lines?
2. collision: does a car with physics switched off still stop the player's car?
3. batch:     how long does moving 80 cars per frame take (physics off, one batch call)?

CARLA must already run (tools/start_carla.py). Nothing here needs the wheel or a window.
"""

from __future__ import annotations

import logging
import math
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402
from shocksim.sim.connection import carla_session  # noqa: E402

log = logging.getLogger("spike")


def test_lights(sim: Any, spawn: Any) -> None:
    import carla

    lights = list(sim.world.get_actors().filter("traffic.traffic_light*"))
    log.info("lights: %d on the map", len(lights))
    near = min(lights, key=lambda a: a.get_location().distance(spawn.location))
    stops = near.get_stop_waypoints()
    log.info(
        "lights: nearest light has %d stop waypoints, group size %d",
        len(stops),
        len(near.get_group_traffic_lights()),
    )
    for want in (carla.TrafficLightState.Red, carla.TrafficLightState.Green):
        near.freeze(True)
        near.set_state(want)
        for _ in range(300):
            sim.tick()  # about 10 s: a normal cycle would change state in that time
        log.info(
            "lights: set %s, 10 s later it shows %s, frozen=%s",
            want,
            near.get_state(),
            near.is_frozen(),
        )
    near.freeze(False)


def test_collision(sim: Any, spawn: Any) -> None:
    import carla

    lib = sim.world.get_blueprint_library()
    bp = lib.find("vehicle.lincoln.mkz")
    wp = sim.world.get_map().get_waypoint(spawn.location)
    ahead = wp.next(25.0)[0].transform
    ahead.location.z += 0.5
    a = sim.actors.add(sim.world.spawn_actor(bp, spawn))
    b = sim.actors.add(sim.world.spawn_actor(bp, ahead))
    sim.tick()
    b.set_simulate_physics(False)
    hits: list[Any] = []
    sensor = sim.actors.add(
        sim.world.spawn_actor(lib.find("sensor.other.collision"), carla.Transform(), attach_to=a)
    )
    sensor.listen(hits.append)
    b0 = b.get_location()
    for _ in range(240):
        a.apply_control(carla.VehicleControl(throttle=1.0))
        sim.tick()
    gap = a.get_location().distance(b.get_location())
    moved = b.get_location().distance(b0)
    log.info(
        "collision: events=%d, final gap=%.1f m (start 25), other car moved %.2f m, "
        "my speed %.1f m/s",
        len(hits),
        gap,
        moved,
        a.get_velocity().length(),
    )
    log.info(
        "collision: verdict %s",
        "physics-off car is solid" if hits and gap > 1.0 else "NOT solid: passes through",
    )


def test_batch(sim: Any, spawn: Any) -> None:
    import carla

    lib = sim.world.get_blueprint_library()
    bp = lib.filter("vehicle.audi.tt")[0]
    points = sorted(
        sim.world.get_map().get_spawn_points(), key=lambda p: p.location.distance(spawn.location)
    )[1:81]
    results = sim.client.apply_batch_sync([carla.command.SpawnActor(bp, p) for p in points], True)
    cars = [r.actor_id for r in results if not r.error]
    for actor in sim.world.get_actors(cars):
        sim.actors.add(actor)
        actor.set_simulate_physics(False)
    sim.tick()
    actors = list(sim.world.get_actors(cars))
    times = []
    ticks = []
    for _ in range(120):
        t0 = time.perf_counter()
        cmds = []
        for actor in actors:
            tf = actor.get_transform()
            yaw = math.radians(tf.rotation.yaw)
            tf.location.x += 0.3 * math.cos(yaw)
            tf.location.y += 0.3 * math.sin(yaw)
            cmds.append(carla.command.ApplyTransform(actor, tf))
        sim.client.apply_batch(cmds)
        t1 = time.perf_counter()
        sim.tick()
        times.append(t1 - t0)
        ticks.append(time.perf_counter() - t1)
    log.info(
        "batch: %d cars physics off; moving them %.1f ms/frame, world step %.1f ms/frame",
        len(actors),
        1000 * sum(times) / len(times),
        1000 * sum(ticks) / len(ticks),
    )


def main() -> int:
    logs = Path(__file__).resolve().parents[1] / "logs"
    logs.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(logs / "traffic_spike.log", encoding="utf-8"),
        ],
    )
    cfg = load_config().session
    with carla_session(cfg.carla) as sim:
        spawn = sim.world.get_map().get_spawn_points()[cfg.ego.spawn_point]
        sim.tick()
        for test in (test_lights, test_collision, test_batch):
            try:
                test(sim, spawn)
            except Exception as exc:  # report and go on with the next test
                log.error("%s FAILED: %r", test.__name__, exc)
    log.info("spike done; report is in logs/traffic_spike.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
