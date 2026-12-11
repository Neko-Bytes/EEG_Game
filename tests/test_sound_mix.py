import dataclasses

import pytest

from shocksim.config import load_config
from shocksim.core.gears import DRIVE, NEUTRAL
from shocksim.core.sound_mix import (
    AMBIENCE,
    ROAD,
    TYRES,
    WIND,
    CarSound,
    engine_rpm,
    layer_weights,
    mix,
)

CFG = load_config().session.sound


def test_rpm_climbs_in_a_gear_and_drops_after_a_shift():
    top = CFG.gear_top_kmh[0]
    assert engine_rpm(0.0, 0.0, DRIVE, CFG) == CFG.idle_rpm
    before = engine_rpm(top - 0.5, 0.5, DRIVE, CFG)
    after = engine_rpm(top + 0.5, 0.5, DRIVE, CFG)
    assert before > after >= CFG.upshift_rpm
    assert engine_rpm(400.0, 1.0, DRIVE, CFG) <= CFG.redline_rpm


def test_neutral_revs_with_the_pedal_only():
    assert engine_rpm(0.0, 0.0, NEUTRAL, CFG) == CFG.idle_rpm
    assert engine_rpm(0.0, 1.0, NEUTRAL, CFG) > 3000


def test_crossfade_is_equal_power_between_neighbours():
    layers = [1000.0, 2000.0, 3000.0]
    w = layer_weights(1500.0, layers)
    assert w[2] == 0.0 and w[0] ** 2 + w[1] ** 2 == pytest.approx(1.0)
    assert layer_weights(500.0, layers) == [1.0, 0.0, 0.0]
    assert layer_weights(9000.0, layers) == [0.0, 0.0, 1.0]


def test_road_and_wind_grow_with_speed_and_tyres_screech_only_when_pushed():
    _, still = mix(CarSound(0.0, 0.0, 0.0, DRIVE, 0.0), CFG)
    _, cruise = mix(CarSound(60.0, 0.3, 0.0, DRIVE, 1.0), CFG)
    _, fast = mix(CarSound(120.0, 0.3, 0.0, DRIVE, 1.0), CFG)
    assert still[ROAD] == still[WIND] == still[TYRES] == 0.0
    assert still[AMBIENCE] > 0
    assert fast[ROAD] >= cruise[ROAD] > 0 and fast[WIND] > cruise[WIND] > 0
    assert cruise[TYRES] == 0.0
    _, stop = mix(CarSound(70.0, 0.0, 1.0, DRIVE, 0.0), CFG)
    _, corner = mix(CarSound(70.0, 0.4, 0.0, DRIVE, CFG.screech_side_full_mps2), CFG)
    assert stop[TYRES] > 0 and corner[TYRES] > 0


def test_volumes_scale_with_the_players_settings():
    silent = dataclasses.replace(CFG, master_pct=0)
    layers, others = mix(CarSound(50.0, 1.0, 1.0, DRIVE, 9.0), silent)
    assert max(layers) == 0.0 and max(others.values()) == 0.0
    no_engine = dataclasses.replace(CFG, engine_pct=0)
    assert max(mix(CarSound(50.0, 1.0, 0.0, DRIVE, 0.0), no_engine)[0]) == 0.0
