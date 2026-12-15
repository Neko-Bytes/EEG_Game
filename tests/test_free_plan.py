from dataclasses import replace

from shocksim.config import load_config
from shocksim.core.free_plan import FreePlan


def cfg(**kw):  # type: ignore[no-untyped-def]
    return replace(load_config().session.free_events, **kw)


def test_off_never_due() -> None:
    p = FreePlan(cfg(mode="off"))
    assert not p.due(10_000)


def test_first_then_gap_after_end() -> None:
    p = FreePlan(cfg(mode="normal"))
    assert not p.due(59.0) and p.due(60.0)
    p.finished(100.0, "lead_brake")
    assert not p.due(100.0 + 69.0) and p.due(100.0 + 110.0)


def test_test_mode_is_faster() -> None:
    p = FreePlan(cfg(mode="test"))
    assert p.due(15.0)
    p.finished(20.0, "x")
    assert p.due(20.0 + 45.0)


def test_never_same_type_twice_and_balanced() -> None:
    p = FreePlan(cfg(types=["a", "b", "c"]))
    seq = []
    for _ in range(30):
        t = p.pick()
        seq.append(t)
        p.finished(0.0, t)
    assert all(x != y for x, y in zip(seq, seq[1:], strict=False))
    assert {seq.count(n) for n in "abc"} <= {9, 10, 11}


def test_fair_and_postpone() -> None:
    p = FreePlan(cfg())
    assert p.fair(50.0, True) and not p.fair(10.0, True) and not p.fair(50.0, False)
    p.postpone(5.0)
    assert p.due_s == 5.0 + p._cfg.retry_s


def test_big_map_never_has_events() -> None:
    from shocksim.config import PlayerSettings

    app = load_config()
    player = replace(PlayerSettings.defaults(app, "Town12"), accident_events="test")
    assert player.apply(app).session.free_events.mode == "off"
    small = replace(PlayerSettings.defaults(app, "Town10HD"), accident_events="test")
    assert small.apply(app).session.free_events.mode == "test"


def test_not_allowed_means_disabled_whatever_the_mode() -> None:
    assert not FreePlan(cfg(allowed=False, mode="test")).enabled
