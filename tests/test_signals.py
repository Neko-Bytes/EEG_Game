"""Green-biased lights: pure decision logic (core/signals.py) and the CARLA glue with fakes."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

from shocksim.config import SignalConfig, load_config
from shocksim.core.signals import ManagedLight, Show, SignalPlan, StopPoint, distance_ahead_m
from shocksim.sim.signals import SignalManager
from shocksim.sim.traffic import DriverView


def cfg(**kw: Any) -> SignalConfig:
    return replace(load_config().session.signals, **kw)


def test_config_loads_and_validates() -> None:
    cfg().validate()


def test_stop_line_ahead_in_my_lane() -> None:
    stop = StopPoint(100.0, 0.0, 0.0)
    assert distance_ahead_m(0, 0, 0, stop, cfg()) == 100.0
    assert distance_ahead_m(120, 0, 0, stop, cfg()) == -20.0  # passed


def test_other_directions_and_streets_do_not_count() -> None:
    c = cfg()
    assert distance_ahead_m(0, 0, 0, StopPoint(100, 0, 180), c) is None  # oncoming
    assert distance_ahead_m(0, 0, 0, StopPoint(100, 0, 90), c) is None  # cross street
    assert distance_ahead_m(0, 0, 0, StopPoint(100, 30, 0), c) is None  # parallel road


def test_plan_is_reproducible_and_mostly_green() -> None:
    c = cfg(red_probability=0.2)
    a = [SignalPlan(c).next_is_green() for _ in range(1)]
    p1, p2 = SignalPlan(c), SignalPlan(c)
    run1 = [p1.next_is_green() for _ in range(500)]
    assert run1 == [p2.next_is_green() for _ in range(500)]
    assert 0.1 < run1.count(False) / 500 < 0.25
    assert a


def test_no_reds_closer_together_than_the_minimum() -> None:
    plan = SignalPlan(cfg(red_probability=1.0, min_greens_between_reds=2))
    seq = [plan.next_is_green() for _ in range(9)]
    assert seq == [False, True, True, False, True, True, False, True, True]


def test_green_light_stays_green_then_releases() -> None:
    c = cfg()
    light = ManagedLight(c, green=True, now_s=0.0)
    assert light.update(1.0, 100.0, 10.0).show is Show.GREEN
    assert light.update(9.0, -c.release_behind_m - 1, 10.0).release


def test_red_is_held_until_driver_stopped_and_waited() -> None:
    c = cfg(red_hold_s=4.0, red_max_s=25.0)
    light = ManagedLight(c, green=False, now_s=0.0)
    assert light.update(1.0, 100.0, 12.0).show is Show.RED  # approaching
    assert light.update(8.0, 10.0, 0.0).show is Show.RED  # stopped, waiting starts
    assert light.update(11.0, 10.0, 0.0).show is Show.RED
    assert light.update(12.5, 10.0, 0.0).show is Show.GREEN  # waited red_hold_s


def test_red_does_not_end_while_still_rolling() -> None:
    c = cfg(red_hold_s=4.0)
    light = ManagedLight(c, green=False, now_s=0.0)
    for t in (1.0, 5.0, 10.0):
        assert light.update(t, 15.0, 5.0).show is Show.RED


def test_red_never_longer_than_max() -> None:
    c = cfg(red_max_s=25.0)
    light = ManagedLight(c, green=False, now_s=0.0)
    assert light.update(26.0, 50.0, 3.0).show is Show.GREEN


# --- glue, with fake CARLA lights -------------------------------------------------------


class FakeLight:
    def __init__(self, id_: int, x: float, y: float, stop_yaw: float, group: list[Any]) -> None:
        self.id = id_
        self._loc = SimpleNamespace(x=x, y=y)
        self._stop = SimpleNamespace(
            transform=SimpleNamespace(
                location=SimpleNamespace(x=x, y=y), rotation=SimpleNamespace(yaw=stop_yaw)
            )
        )
        self.group = group
        self.state = "?"
        self.frozen = False

    def get_location(self) -> Any:
        return self._loc

    def get_stop_waypoints(self) -> list[Any]:
        return [self._stop]

    def get_group_traffic_lights(self) -> list[Any]:
        return self.group

    def set_state(self, s: str) -> None:
        self.state = s

    def freeze(self, f: bool) -> None:
        self.frozen = f


class FakeWorld:
    def __init__(self, lights: list[FakeLight]) -> None:
        self._lights = lights

    def get_actors(self) -> "FakeWorld":
        return self

    def filter(self, _pattern: str) -> list[FakeLight]:
        return self._lights


def junction() -> tuple[FakeWorld, FakeLight, FakeLight]:
    group: list[Any] = []
    mine = FakeLight(1, 100.0, 0.0, 0.0, group)  # controls cars driving east
    cross = FakeLight(2, 100.0, 10.0, 90.0, group)  # controls cars driving north
    group += [mine, cross]
    return FakeWorld([mine, cross]), mine, cross


def test_manager_sets_driver_green_cross_red_then_releases() -> None:
    world, mine, cross = junction()
    c = cfg(red_probability=0.0)
    mgr = SignalManager(world, c, states=("G", "R"))
    view = DriverView(0.0, 0.0, 0.0)
    mgr.step(view, 10.0, 0.0)  # 100 m away, inside decide_distance_m
    assert (mine.state, cross.state) == ("G", "R")
    assert mine.frozen and cross.frozen
    mgr.step(DriverView(130.0, 0.0, 0.0), 10.0, 5.0)  # 30 m past the line
    assert not mine.frozen and not cross.frozen
    assert mgr.green_met == 1 and mgr.red_met == 0


def test_manager_red_shows_driver_red_cross_green() -> None:
    world, mine, cross = junction()
    mgr = SignalManager(world, cfg(red_probability=1.0), states=("G", "R"))
    mgr.step(DriverView(0.0, 0.0, 0.0), 10.0, 0.0)
    assert (mine.state, cross.state) == ("R", "G")
    assert mgr.red_met == 1


def test_manager_ignores_lights_too_far_away() -> None:
    world, mine, _ = junction()
    mgr = SignalManager(world, cfg(), states=("G", "R"))
    mgr.step(DriverView(-500.0, 0.0, 0.0), 10.0, 0.0)
    assert not mine.frozen
