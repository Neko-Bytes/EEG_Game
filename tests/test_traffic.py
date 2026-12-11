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
from shocksim.sim.traffic import (
    BlueprintInfo,
    DriverView,
    SightCheck,
    SpotRing,
    StillWatch,
    cyclist_pool,
    group_spots,
    pick_spawn_points,
    plan_recycle,
    vehicle_pool,
)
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
ORIGIN = DriverView(0.0, 0.0, 0.0)  # at the origin, looking along +x


def test_spawn_points_respect_min_and_max_distance():
    chosen = pick_spawn_points(POINTS, ORIGIN, SpotRing(30.0, 200.0), 50, random.Random(1))
    distances = [POINTS[i][0] for i in chosen]
    assert distances and all(30 <= d <= 200 for d in distances)
    assert len(chosen) == len(set(chosen))


def test_spawn_points_whole_map_when_max_is_zero():
    chosen = pick_spawn_points(POINTS, ORIGIN, SpotRing(30.0, 0.0), 500, random.Random(1))
    assert len(chosen) == 97  # all points except 0, 10 and 20 m


def test_spawn_points_same_seed_same_city():
    a = pick_spawn_points(POINTS, ORIGIN, SpotRing(30.0, 0.0), 20, random.Random(7))
    b = pick_spawn_points(POINTS, ORIGIN, SpotRing(30.0, 0.0), 20, random.Random(7))
    c = pick_spawn_points(POINTS, ORIGIN, SpotRing(30.0, 0.0), 20, random.Random(8))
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


def test_view_cone_hides_points_in_front_only():
    ahead, behind, side = (100.0, 10.0), (-100.0, 0.0), (0.0, 100.0)
    assert ORIGIN.can_see(ahead, 70.0)
    assert not ORIGIN.can_see(behind, 70.0)
    assert not ORIGIN.can_see(side, 70.0)  # 90 deg off the heading
    assert DriverView(0.0, 0.0, 180.0).can_see(behind, 70.0)  # yaw wraps around


def test_sight_check_uses_rays_only_in_view_and_within_budget():
    rays = []

    def blocked(p):
        rays.append(p)
        return p[1] > 0  # pretend buildings stand on the left

    check = SightCheck(ORIGIN, 70.0, blocked, ray_budget=2)
    assert check((-100.0, 0.0))  # behind: hidden, no ray
    assert check((100.0, 10.0))  # ahead but blocked
    assert not check((100.0, -10.0))  # ahead, clear line of sight
    assert not check((100.0, 20.0))  # budget used up: counts as visible
    assert len(rays) == 2


def everywhere(p):
    return True


RING = SpotRing(120.0, 250.0)


def test_recycle_moves_far_actors_to_free_spots_in_the_ring():
    actors = [(10.0, 0.0), (500.0, 0.0), (900.0, 0.0)]  # near, far, farthest
    spots = [(50.0, 0.0), (150.0, 0.0), (200.0, 0.0), (1000.0, 0.0)]  # too close, ok, ok, too far
    moves = plan_recycle(actors, ORIGIN, spots, 250, RING, 20, 5, random.Random(1), everywhere)
    assert sorted(a for a, _ in moves) == [1, 2]
    assert sorted(s for _, s in moves) == [1, 2]


def test_recycle_respects_clearance_and_limit():
    actors = [(150.0, 5.0), (600.0, 0.0), (700.0, 0.0), (800.0, 0.0)]
    spots = [(150.0, 0.0), (0.0, 150.0), (0.0, 155.0), (-150.0, 0.0)]
    moves = plan_recycle(actors, ORIGIN, spots, 250, RING, 20, 2, random.Random(1), everywhere)
    assert len(moves) == 2  # max_moves
    assert [a for a, _ in moves] == [3, 2]  # farthest first
    used = {s for _, s in moves}
    assert 0 not in used  # next to actor 0
    assert not {1, 2} <= used  # 5 m apart: only one of them


def test_recycle_only_to_hidden_spots_and_prefers_ahead():
    spots = [(-150.0, 0.0), (150.0, 0.0), (160.0, 60.0)]  # behind, ahead visible, ahead hidden
    hidden = {(-150.0, 0.0), (160.0, 60.0)}
    moves = plan_recycle(
        [(900.0, 0.0)], ORIGIN, spots, 250, RING, 20, 3, random.Random(1), lambda p: p in hidden
    )
    assert moves == [(0, 2)]  # the hidden spot ahead wins over the one behind


def test_recycle_nothing_far():
    moves = plan_recycle(
        [(10.0, 0.0)], ORIGIN, [(150.0, 0.0)], 250, RING, 20, 3, random.Random(1), everywhere
    )
    assert moves == []


def test_nav_pool_keeps_only_near_points_and_drops_them_when_left_behind():
    from shocksim.sim.traffic import NavPool

    pool = NavPool(keep_m=450.0, capacity=3)
    pool.add(ORIGIN, (-200.0, 0.0, 0.0))
    pool.add(ORIGIN, (900.0, 0.0, 0.0))  # too far: ignored
    assert pool.points == [(-200.0, 0.0, 0.0)]
    pool.add(DriverView(1000.0, 0.0, 0.0), (1100.0, 0.0, 0.0))  # driver moved on
    assert pool.points == [(1100.0, 0.0, 0.0)]


def test_nav_pool_capacity():
    from shocksim.sim.traffic import NavPool

    pool = NavPool(keep_m=450.0, capacity=2)
    for x in (-150.0, -160.0, -170.0):
        pool.add(ORIGIN, (x, 0.0, 0.0))
    assert len(pool.points) == 2


def test_nav_pool_take_respects_ring_view_and_clearance():
    from shocksim.sim.traffic import NavPool

    pool = NavPool(keep_m=450.0, capacity=10)
    for p in [(200.0, 0.0, 1.0), (-50.0, 0.0, 1.0), (-200.0, 0.0, 1.0), (-300.0, 0.0, 1.0)]:
        pool.add(ORIGIN, p)  # visible, too close, next to someone, fine
    ring = SpotRing(120.0, 450.0)

    def hidden(p):
        return not ORIGIN.can_see(p, 70.0)

    assert pool.take(ORIGIN, ring, [(-205.0, 0.0)], 20.0, hidden) == (-300.0, 0.0, 1.0)
    assert pool.take(ORIGIN, ring, [(-205.0, 0.0)], 20.0, hidden) is None
    assert len(pool.points) == 3


def test_standing_groups_face_each_other_at_the_spacing():
    import math

    spots = group_spots((10.0, 20.0), 3, 1.1, random.Random(1))
    assert len(spots) == 3
    for i, (x, y, yaw) in enumerate(spots):
        nx, ny, _ = spots[(i + 1) % 3]
        assert math.hypot(nx - x, ny - y) == pytest.approx(1.1)
        to_centre = math.degrees(math.atan2(20.0 - y, 10.0 - x))
        assert (yaw - to_centre + 180) % 360 - 180 == pytest.approx(0.0, abs=1e-6)
    (alone,) = group_spots((1.0, 2.0), 1, 1.1, random.Random(1))
    assert alone[:2] == (1.0, 2.0)


def test_still_watch_reports_cars_stuck_for_no_reason():
    watch = StillWatch(limit_s=6.0)
    for _ in range(2):
        assert watch.update([(1, 0.0, False), (2, 0.0, True), (3, 9.0, False)], 2.0) == []
    assert watch.update([(1, 0.0, False), (2, 0.0, True), (3, 0.0, False)], 2.0) == [1]
    assert watch.update([(1, 3.0, False)], 2.0) == []  # it drove off: the count starts again
    watch.update([(4, 0.0, False)], 6.0)
    watch.forget(4)
    assert watch.update([(4, 0.0, False)], 2.0) == []


def test_recycle_moves_the_given_movers_even_when_near():
    view = DriverView(0.0, 0.0, 0.0)
    actors = [(10.0, 0.0), (500.0, 0.0)]
    spots = [(-150.0, 0.0), (-160.0, 40.0)]
    ring = SpotRing(120.0, 250.0)
    moves = plan_recycle(
        actors, view, spots, 400.0, ring, 15.0, 3, random.Random(1), everywhere, movers=[0]
    )
    assert [a for a, _ in moves] == [0]  # only the stuck one, though the other is far


def test_sight_check_counts_what_the_mirrors_show_as_seen():
    view = DriverView(0.0, 0.0, 0.0)
    no_rays = SightCheck(view, 110.0, lambda p: True, ray_budget=0, rear_half_angle_deg=30.0)
    assert not no_rays((-200.0, 0.0))  # straight behind: in the mirror, so visible
    assert no_rays((-50.0, 100.0))  # behind, but off to the side of the mirrors: hidden
    plain = SightCheck(view, 110.0, lambda p: True, ray_budget=0)
    assert plain((-200.0, 0.0))  # without mirrors straight behind is hidden
