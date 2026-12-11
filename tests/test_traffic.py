import random
import threading
from dataclasses import replace
from types import SimpleNamespace

import pytest

from shocksim.config import load_config
from shocksim.core import markers
from shocksim.core.frame_stats import summarize
from shocksim.core.typed import ConfigError
from shocksim.session.state import DriveState, PhotodiodeSink
from shocksim.sim.stepper import PipelinedStepper
from shocksim.sim.traffic import BlueprintInfo, cyclist_pool, pick_spawn_points, vehicle_pool
from shocksim.sim.world import split_walker_ais

BLUEPRINTS = [
    BlueprintInfo("vehicle.tesla.model3", "car", 4),
    BlueprintInfo("vehicle.ambulance.ford", "truck", 4),
    BlueprintInfo("vehicle.carlacola.actors", "truck", 4),
    BlueprintInfo("vehicle.dodgecop.charger", "car", 4),
    BlueprintInfo("vehicle.gazelle.omafiets", "bicycle", 2),
    BlueprintInfo("vehicle.yamaha.yzf", "motorcycle", 2),
]


def test_vehicle_pool_keeps_wanted_types_and_drops_event_vehicles():
    pool = vehicle_pool(BLUEPRINTS, ["car", "truck"], ["ambulance", "dodgecop"])
    assert pool == ["vehicle.carlacola.actors", "vehicle.tesla.model3"]


def test_bicycles_are_never_motor_traffic():
    assert "vehicle.gazelle.omafiets" not in vehicle_pool(BLUEPRINTS, ["car", "motorcycle"], [])
    assert cyclist_pool(BLUEPRINTS) == ["vehicle.gazelle.omafiets"]


POINTS = [(float(x), 0.0) for x in range(0, 1000, 10)]  # every 10 m along a line


def test_spawn_points_respect_min_and_max_distance():
    chosen = pick_spawn_points(POINTS, (0.0, 0.0), 50, 30.0, 200.0, random.Random(1))
    distances = [POINTS[i][0] for i in chosen]
    assert distances and all(30 <= d <= 200 for d in distances)
    assert len(chosen) == len(set(chosen))


def test_spawn_points_whole_map_when_max_is_zero():
    chosen = pick_spawn_points(POINTS, (0.0, 0.0), 500, 30.0, 0.0, random.Random(1))
    assert len(chosen) == 97  # all points except 0, 10 and 20 m


def test_spawn_points_same_seed_same_city():
    a = pick_spawn_points(POINTS, (0.0, 0.0), 20, 30.0, 0.0, random.Random(7))
    b = pick_spawn_points(POINTS, (0.0, 0.0), 20, 30.0, 0.0, random.Random(7))
    c = pick_spawn_points(POINTS, (0.0, 0.0), 20, 30.0, 0.0, random.Random(8))
    assert a == b != c


def test_repo_traffic_config_is_valid():
    t = load_config().session.traffic
    assert t.vehicles > 0 and t.walkers > 0 and t.cyclists > 0
    assert "ambulance" in t.exclude_vehicles  # reserved for the ambulance event


@pytest.mark.parametrize(
    "change, message",
    [
        (dict(walker_speed_min_mps=2.0, walker_speed_max_mps=1.0), "walker_speed_min_mps"),
        (dict(max_spawn_distance_m=10.0, min_spawn_distance_m=30.0), "max_spawn_distance_m"),
        (dict(walker_cross_factor=1.5), "walker_cross_factor"),
        (dict(cyclists=-1), "cyclists"),
        (dict(vehicle_types=[]), "vehicle_types"),
    ],
)
def test_bad_traffic_settings_are_rejected(change, message):
    t = load_config().session.traffic
    with pytest.raises(ConfigError, match=message):
        replace(t, **change).validate()


def test_walker_ais_are_destroyed_first():
    actors = [
        SimpleNamespace(id=1, type_id="walker.pedestrian.0001"),
        SimpleNamespace(id=2, type_id="controller.ai.walker"),
        SimpleNamespace(id=3, type_id="vehicle.tesla.model3"),
        SimpleNamespace(id=4, type_id="controller.ai.walker"),
    ]
    first, rest = split_walker_ais(actors)
    assert [a.id for a in first] == [2, 4]
    assert [a.id for a in rest] == [1, 3]


class FakeWorld:
    """Counts ticks; each tick blocks until released, like CARLA in sync mode."""

    def __init__(self) -> None:
        self.frame = 100
        self.release = threading.Event()

    def tick(self) -> int:
        self.release.wait(timeout=2)
        self.frame += 1
        return self.frame


def test_stepper_runs_one_step_at_a_time():
    world = FakeWorld()
    stepper = PipelinedStepper(world.tick)
    assert stepper.wait() is None  # nothing started yet
    stepper.start()
    with pytest.raises(RuntimeError):
        stepper.start()  # never two steps in flight
    world.release.set()
    assert stepper.wait() == 101
    assert stepper.last_frame == 101
    stepper.start()
    assert stepper.wait() == 102
    stepper.close()


def test_stepper_close_finishes_the_running_step():
    world = FakeWorld()
    world.release.set()
    stepper = PipelinedStepper(world.tick)
    stepper.start()
    stepper.close()
    assert world.frame == 101


def test_photodiode_waits_for_the_picture_of_the_event(ctx):
    state = DriveState()
    # loop frame k: event + marker. Draw at k+1 = older picture (square off),
    # draw at k+2 = the event's picture (square on). See session/runner.py.
    pd = PhotodiodeSink(state, frames_on=2, delay_frames=1)
    ctx.markers = pd
    ctx.emit(markers.event_marker("lead_brake", markers.STAGE_ONSET))
    shown = []
    for _ in range(5):
        shown.append(state.photodiode_on)
        pd.frame_shown()
    assert shown == [False, True, True, False, False]


def test_frame_summary():
    times = [1 / 30] * 990 + [0.05] * 10  # 1% of frames slow
    s = summarize(times, min_fps=29.0)
    assert s.frames == 1000
    assert s.share_at_min_fps == pytest.approx(0.99)
    assert s.worst_frame_ms == pytest.approx(50.0)
    assert 29 < s.mean_fps < 30
    assert "99.00% of frames at 29+ fps" in s.line()
    assert summarize([], 29.0).frames == 0


def test_recycle_moves_far_actors_to_free_spots_in_the_ring() -> None:
    import random

    from shocksim.sim.traffic import plan_recycle

    actors = [(10.0, 0.0), (500.0, 0.0), (900.0, 0.0)]  # near, far, farthest
    spots = [(50.0, 0.0), (150.0, 0.0), (200.0, 0.0), (1000.0, 0.0)]  # too close, ok, ok, too far
    moves = plan_recycle(actors, (0.0, 0.0), spots, 250, 120, 250, 20, 5, random.Random(1))
    assert sorted(a for a, _ in moves) == [1, 2]
    assert sorted(s for _, s in moves) == [1, 2]


def test_recycle_respects_clearance_and_limit() -> None:
    import random

    from shocksim.sim.traffic import plan_recycle

    actors = [(150.0, 5.0), (600.0, 0.0), (700.0, 0.0), (800.0, 0.0)]
    spots = [(150.0, 0.0), (0.0, 150.0), (0.0, 155.0), (-150.0, 0.0)]
    moves = plan_recycle(actors, (0.0, 0.0), spots, 250, 120, 250, 20, 2, random.Random(1))
    assert len(moves) == 2  # max_moves
    assert [a for a, _ in moves] == [3, 2]  # farthest first
    used = {s for _, s in moves}
    assert 0 not in used  # next to actor 0
    assert not {1, 2} <= used  # 5 m apart: only one of them


def test_recycle_nothing_far() -> None:
    import random

    from shocksim.sim.traffic import plan_recycle

    assert (
        plan_recycle(
            [(10.0, 0.0)], (0.0, 0.0), [(150.0, 0.0)], 250, 120, 250, 20, 3, random.Random(1)
        )
        == []
    )
