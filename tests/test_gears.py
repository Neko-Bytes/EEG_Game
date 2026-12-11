import pytest

from shocksim.core.gears import DRIVE, NEUTRAL, REVERSE, GearBox, drive_command


def test_paddles_step_through_r_n_d_and_stop_at_the_ends():
    box = GearBox(NEUTRAL, max_shift_speed_kmh=5.0)
    assert box.shift(+1, 0.0) and box.gear == DRIVE
    assert not box.shift(+1, 0.0) and box.gear == DRIVE  # no gear above D
    assert box.shift(-1, 0.0) and box.gear == NEUTRAL
    assert box.shift(-1, 0.0) and box.gear == REVERSE
    assert not box.shift(-1, 0.0) and box.gear == REVERSE


def test_no_shift_while_moving_faster_than_the_limit():
    box = GearBox(DRIVE, max_shift_speed_kmh=5.0)
    assert not box.shift(-1, 30.0)
    assert box.gear == DRIVE and box.refused == 1
    assert box.shift(-1, 4.0) and box.gear == NEUTRAL


def test_neutral_cuts_the_throttle_and_reverse_drives_backwards():
    assert drive_command(NEUTRAL, 0.8, 0.1) == drive_command(NEUTRAL, 0.0, 0.1)
    assert drive_command(NEUTRAL, 0.8, 0.1).throttle == 0.0
    assert drive_command(REVERSE, 0.5, 0.0).reverse
    assert not drive_command(DRIVE, 0.5, 0.0).reverse
    assert drive_command(DRIVE, 0.5, 0.2).brake == 0.2


def test_unknown_start_gear_is_rejected():
    with pytest.raises(ValueError):
        GearBox("P", 5.0)
