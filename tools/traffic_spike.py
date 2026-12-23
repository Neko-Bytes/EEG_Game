"""PC checks for the traffic rebuild: four quick tests, one report in logs/traffic_spike.log.

    python tools/traffic_spike.py          (or double-click Traffic Spike.bat)

1. lights:    can one light be frozen and set from Python, and does it report stop lines?
2. collision: does a car with physics switched off still stop the player's car?
3. batch:     how long does moving 80 cars per frame take (physics off, one batch call)?
4. physics:   what do 10, 20 and 30 full-physics cars cost when we steer them ourselves?

CARLA must already run (tools/start_carla.py). Nothing here needs the wheel or a window.
"""

from __future__ import annotations

import argparse
import logging
import math
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402
from shocksim.sim.connection import carla_session  # noqa: E402

log = logging.getLogger("spike")
LIGHT_TICKS = 300  # 10 s


def test_lights(sim: Any, spawn: Any) -> None:
    """CARLA's docs say freeze() on one light stops ALL lights; the far light settles it."""
    import carla

    lights = list(sim.world.get_actors().filter("traffic.traffic_light*"))
    log.info("lights: %d on the map", len(lights))
    if not lights:
        return
    near = min(lights, key=lambda a: a.get_location().distance(spawn.location))
    group = {a.id for a in near.get_group_traffic_lights()}
    others = [a for a in lights if a.id not in group and a.id != near.id]
    stops = near.get_stop_waypoints()
    log.info("lights: nearest has %d stop waypoints, group size %d", len(stops), len(group))
    for wp in stops[:4]:
        log.info(
            "lights: stop line %.0f m from the light, lane yaw %.0f, light yaw %.0f",
            wp.transform.location.distance(near.get_location()),
            wp.transform.rotation.yaw,
            near.get_transform().rotation.yaw,
        )

    def changes(ticks: int) -> int:
        """How many of the other groups' lights change state while this many steps pass."""
        before = {a.id: a.get_state() for a in others}
        changed = set()
        for _ in range(ticks):
            sim.tick()
            changed |= {a.id for a in others if a.get_state() != before[a.id]}
        return len(changed)

    log.info("lights: nothing frozen: %d of %d others change", changes(LIGHT_TICKS), len(others))
    for want in (carla.TrafficLightState.Red, carla.TrafficLightState.Green):
        near.set_state(want)
        near.freeze(True)
        moved = changes(LIGHT_TICKS)
        log.info(
            "lights: set %s + freeze; %d steps later it shows %s, others changing: %d of %d",
            want,
            LIGHT_TICKS,
            near.get_state(),
            moved,
            len(others),
        )
        near.freeze(False)
    near.set_state(carla.TrafficLightState.Green)
    near.set_green_time(1000.0)
    moved = changes(LIGHT_TICKS)
    log.info(
        "lights: long green time instead of freeze: shows %s, others changing: %d of %d",
        near.get_state(),
        moved,
        len(others),
    )
    near.reset_group()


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
    bp = lib.find("vehicle.lincoln.mkz")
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


def test_physics(sim: Any, spawn: Any) -> None:
    """The deciding number for "real" cars near the driver: what do they cost per step when we
    steer them ourselves, without the Traffic Manager?"""
    import carla

    bp = sim.world.get_blueprint_library().find("vehicle.lincoln.mkz")
    points = sorted(
        sim.world.get_map().get_spawn_points(), key=lambda p: p.location.distance(spawn.location)
    )
    cars: list[int] = []
    for wanted in (0, 10, 20, 30):
        new = points[len(cars) + 1 : wanted + 1]
        results = sim.client.apply_batch_sync([carla.command.SpawnActor(bp, p) for p in new], True)
        fresh = [r.actor_id for r in results if not r.error]
        for actor in sim.world.get_actors(fresh):
            sim.actors.add(actor)
        cars += fresh
        for _ in range(30):  # let them settle on their wheels
            sim.tick()
        ours, step = [], []
        for _ in range(120):
            t0 = time.perf_counter()
            snap = sim.world.get_snapshot()
            cmds = []
            for car_id in cars:
                state = snap.find(car_id)
                slow = state is not None and state.get_velocity().length() < 5.0
                cmds.append(
                    carla.command.ApplyVehicleControl(
                        car_id, carla.VehicleControl(throttle=0.4 if slow else 0.0)
                    )
                )
            sim.client.apply_batch(cmds)
            t1 = time.perf_counter()
            sim.tick()
            ours.append(t1 - t0)
            step.append(time.perf_counter() - t1)
        log.info(
            "physics: %d full-physics cars: our part %.1f ms, world step median %.1f ms, "
            "95th percentile %.1f ms",
            len(cars),
            1000 * sum(ours) / len(ours),
            1000 * sorted(step)[len(step) // 2],
            1000 * sorted(step)[int(len(step) * 0.95)],
        )


def save_map(sim: Any) -> None:
    """Keep the road map so tools/lane_sim.py can test our traffic on it without CARLA."""
    carla_map = sim.world.get_map()
    folder = Path(__file__).resolve().parents[1] / "logs" / "maps"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{carla_map.name.split('/')[-1]}.xodr"
    target.write_text(carla_map.to_opendrive(), encoding="utf-8")
    log.info("map: saved %s", target)


def main() -> int:
    ap = argparse.ArgumentParser(description="PC checks for the traffic rebuild")
    ap.add_argument("--map", help="map to test on (default: carla.map in session.yaml)")
    args = ap.parse_args()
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
    carla_cfg = replace(cfg.carla, map=args.map) if args.map else cfg.carla
    for test in (test_lights, test_collision, test_batch, test_physics):
        # A fresh session per test: the cars of one must not slow down the next.
        with carla_session(carla_cfg) as sim:
            sim.tick()
            if test is test_lights:
                save_map(sim)
            points = sim.world.get_map().get_spawn_points()
            spawn = points[cfg.ego.spawn_point % len(points)]
            sim.world.get_spectator().set_transform(spawn)
            for _ in range(cfg.carla.streaming_settle_frames):
                sim.tick()
            try:
                test(sim, spawn)
            except Exception as exc:  # report and go on with the next test
                log.error("%s FAILED: %r", test.__name__, exc)
    log.info("spike done; report is in logs/traffic_spike.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
