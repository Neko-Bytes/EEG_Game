from shocksim.core.junction_rules import HoldBook, can_stop_before, pocket_blocked

POCKET = [(0.0, 0.0), (3.0, 0.0), (6.0, 0.0)]


def test_slow_car_in_pocket_blocks() -> None:
    assert pocket_blocked(POCKET, [(3.5, 0.5, 0.0)], 2.0, 2.0)


def test_moving_car_or_far_car_does_not_block() -> None:
    assert not pocket_blocked(POCKET, [(3.0, 0.0, 6.0)], 2.0, 2.0)
    assert not pocket_blocked(POCKET, [(3.0, 9.0, 0.0)], 2.0, 2.0)


def test_can_stop_before() -> None:
    assert can_stop_before(20.0, 8.0, 4.0, 2.0)  # needs 8 + 2 m
    assert not can_stop_before(6.0, 8.0, 4.0, 2.0)


def test_hold_expires_then_cools_down() -> None:
    b = HoldBook(max_hold_s=5.0, cooldown_s=10.0)
    assert not b.update(1, False, 0.0)
    assert b.update(1, True, 1.0)
    assert b.update(1, True, 5.0)
    assert not b.update(1, True, 6.5)  # held 5.5 s: let go
    assert not b.update(1, True, 8.0)  # cooling down
    assert b.update(1, True, 17.0)


def test_release() -> None:
    b = HoldBook(5.0, 10.0)
    b.update(7, True, 0.0)
    assert b.release(7)
    assert not b.release(7)
