from dataclasses import dataclass

import pytest

from shocksim.core.typed import ConfigError
from shocksim.events import registry
from shocksim.events.base import BaseParams, EventState, ShockEvent


class FakeWorld:
    def __init__(self):
        self.destroyed = []

    def destroy(self, actor):
        self.destroyed.append(actor)


@dataclass(frozen=True)
class DemoParams(BaseParams):
    trigger_frame: int
    duration_frames: int


@registry.register("demo")
class DemoEvent(ShockEvent[DemoParams]):
    Params = DemoParams

    def on_arm(self, ctx):
        self.track("walker")

    def should_trigger(self, ctx):
        return ctx.clock.frame >= self.params.trigger_frame

    def on_update(self, ctx):
        assert self.onset_frame is not None
        return ctx.clock.frame - self.onset_frame >= self.params.duration_frames

    def onset_info(self, ctx):
        return {"distance_m": 25.0}


RAW = {"trigger_frame": 3, "duration_frames": 2, "timeout_s": 10.0}


def run_frames(event, ctx, n):
    for _ in range(n):
        event.tick(ctx)
        ctx.clock.advance(ctx.dt_s)


def test_full_lifecycle(ctx, sink):
    world = FakeWorld()
    ev = registry.create("demo", RAW, world, slot_id="s1")
    ev.arm(ctx)
    run_frames(ev, ctx, 10)
    assert ev.state is EventState.DONE
    assert sink.names == ["DEMO_ARMED", "DEMO_ONSET", "DEMO_END"]
    onset = sink.markers[1]
    assert onset.frame == 3 and onset.info == {"slot": "s1", "distance_m": 25.0}
    assert sink.markers[2].frame == 5
    assert world.destroyed == ["walker"]


def test_timeout_ends_event(ctx, sink):
    ev = registry.create("demo", {**RAW, "duration_frames": 10_000, "timeout_s": 0.5}, FakeWorld())
    ev.arm(ctx)
    run_frames(ev, ctx, 100)
    assert ev.state is EventState.DONE
    assert sink.markers[-1].info["timed_out"] is True


def test_abort_before_onset_is_skipped(ctx, sink):
    world = FakeWorld()
    ev = registry.create("demo", RAW, world)
    ev.arm(ctx)
    ev.abort(ctx, "too close to last event")
    assert ev.state is EventState.SKIPPED
    assert sink.names[-1] == "DEMO_SKIPPED"
    assert world.destroyed == ["walker"]


def test_arm_twice_is_an_error(ctx):
    ev = registry.create("demo", RAW, FakeWorld())
    ev.arm(ctx)
    with pytest.raises(RuntimeError):
        ev.arm(ctx)


def test_bad_params_are_rejected():
    with pytest.raises(ConfigError, match="unknown key"):
        registry.build_params("demo", {**RAW, "speed": 3})
    with pytest.raises(ConfigError, match="timeout_s"):
        registry.build_params("demo", {**RAW, "timeout_s": 0})


def test_check_all_reports_missing_params():
    with pytest.raises(ConfigError, match="no parameters"):
        registry.check_all(["demo"], {})
    with pytest.raises(ConfigError, match="no event registered"):
        registry.check_all(["nope"], {"nope": {}})
