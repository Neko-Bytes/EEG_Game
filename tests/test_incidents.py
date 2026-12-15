from shocksim.core import markers
from shocksim.core.incidents import (
    Cooldown,
    HardBrakeDetector,
    RedLightWatcher,
    cause,
    collision_marker,
)
from shocksim.core.telemetry import CHANNELS, Telemetry


def test_cause() -> None:
    assert cause("") == "driver"
    assert cause("ped_dash") == "scenario:ped_dash"


def test_collision_marker() -> None:
    assert collision_marker("walker.pedestrian.0001") == markers.COLLISION_PERSON
    assert collision_marker("vehicle.audi.a2") == markers.COLLISION_VEHICLE
    assert collision_marker("static.prop.streetbarrier") == markers.COLLISION_OBJECT
    assert collision_marker("") == markers.COLLISION_OBJECT


def test_cooldown() -> None:
    c = Cooldown(2.0)
    assert c.ready(1, 0.0)
    assert not c.ready(1, 1.0)
    assert c.ready(2, 1.0)  # another key
    assert c.ready(1, 2.5)


def test_hard_brake() -> None:
    d = HardBrakeDetector(decel_mps2=7.0, min_kmh=15.0, cooldown_s=3.0)
    assert not d.update(50, -3.0, 0.0)
    assert d.update(50, -8.0, 1.0)
    assert not d.update(40, -9.0, 2.0)  # same stop, still braking
    assert not d.update(10, -9.0, 5.0)  # too slow to matter
    assert d.update(50, -8.0, 5.0)


def test_red_light_only_on_entering() -> None:
    w = RedLightWatcher()
    assert not w.update(False, "red", 0.0)
    assert w.update(True, "red", 1.0)
    assert not w.update(True, "red", 2.0)  # still inside
    assert not w.update(False, "red", 3.0)
    assert not w.update(True, "green", 10.0)


def test_telemetry_row_matches_channels() -> None:
    t = Telemetry(1, 0.03, 1, 2, 3, 4, 50, 0.5, 0.1, 2, 0.4, 0.0, -0.2, "D", 0)
    assert len(t.row()) == len(CHANNELS)
    assert t.row()[CHANNELS.index("gear")] == 1.0


def test_event_cause_window() -> None:
    from shocksim.core.clock import SimClock
    from shocksim.core.context import LoopContext
    from shocksim.core.sinks import MemorySink

    clock = SimClock()
    ctx = LoopContext(clock=clock, markers=MemorySink(), dt_s=1.0, aftermath_s=5.0)
    assert ctx.active_event == ""
    ctx.begin_event("ped_dash")
    assert ctx.active_event == "ped_dash"
    clock.advance(10.0)
    assert ctx.active_event == "ped_dash"  # no end yet
    ctx.end_event()
    clock.advance(4.0)
    assert ctx.active_event == "ped_dash"  # aftermath
    clock.advance(2.0)
    assert ctx.active_event == ""


def test_sliding_cooldown_keeps_one_long_contact_as_one() -> None:
    c = Cooldown(1.0, sliding=True)
    assert c.ready("wall", 0.0)
    assert not c.ready("wall", 0.9)
    assert not c.ready("wall", 1.8)  # still touching: window restarted at 0.9
    assert c.ready("wall", 3.0)  # a new contact after a gap
