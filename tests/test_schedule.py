from typing import Any

import pytest

from shocksim.core.markers import CATCH
from shocksim.core.schedule import Plan, ScheduleError, build_plan, seed_for, validate_plan

TYPES = [
    "lead_brake",
    "ped_dash",
    "cyclist_swerve",
    "red_light",
    "cut_in",
    "oncoming_drift",
    "ambulance",
    "door_open",
]


def make(pid="P01", **kw):
    args: dict[str, Any] = dict(event_types=TYPES, blocks=3, slots_per_block=6, catch_per_block=1)
    args.update(kw)
    return build_plan(pid, **args)


def test_same_participant_same_plan():
    assert make("P01") == make("P01")


def test_different_participants_differ():
    plans = {tuple(map(tuple, make(f"P{i:02d}").blocks)) for i in range(10)}
    assert len(plans) > 1


def test_seed_is_stable():
    # must not change between Python runs or versions
    assert seed_for("P01") == seed_for(" P01 ")
    assert seed_for("P01") == 2835193825022204931


@pytest.mark.parametrize("pid", [f"P{i:02d}" for i in range(50)])
def test_rules_hold_for_many_participants(pid):
    plan = make(pid)
    assert len(plan.blocks) == 3
    assert all(len(b) == 6 for b in plan.blocks)
    assert all(b.count(CATCH) == 1 for b in plan.blocks)
    seq = plan.events_in_order
    assert len(seq) == 15
    assert all(a != b for a, b in zip(seq, seq[1:], strict=False))
    counts = [seq.count(t) for t in TYPES]
    assert max(counts) - min(counts) <= 1
    validate_plan(plan, TYPES, 1)


def test_validate_catches_repeat():
    bad = Plan("X", 0, [["ped_dash", "ped_dash", CATCH]])
    with pytest.raises(ScheduleError, match="twice in a row"):
        validate_plan(bad, ["ped_dash", "lead_brake"], 1)


def test_save_and_load(tmp_path):
    plan = make()
    path = tmp_path / "P01" / "schedule.json"
    plan.save(path)
    assert Plan.load(path) == plan


@pytest.mark.parametrize(
    "kw",
    [
        dict(event_types=[]),
        dict(event_types=["a", "a"]),
        dict(event_types=["a", CATCH]),
        dict(catch_per_block=6),
        dict(blocks=0),
    ],
)
def test_bad_input(kw):
    with pytest.raises(ScheduleError):
        make(**kw)
