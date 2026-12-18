import dataclasses

import pytest

from shocksim.config import load_config
from shocksim.core.sound_pack import (
    MAX_RATIO,
    MIN_RATIO,
    EngineSource,
    parse_pack,
    pick_source,
)
from shocksim.core.traffic_mix import Source, voice, voices

CFG = load_config().session.sound
SRC = [EngineSource("idle.ogg", 850), EngineSource("mid.ogg", 2500), EngineSource("high.ogg", 4500)]


def test_nearest_recording_and_ratio():
    src, ratio = pick_source(2700, SRC)
    assert src.file == "mid.ogg" and ratio == pytest.approx(2700 / 2500)


def test_ratio_is_limited():
    assert pick_source(100, SRC)[1] == MIN_RATIO
    assert pick_source(9000, SRC)[1] == MAX_RATIO


def test_parse_pack_optional_parts():
    p = parse_pack("x", {"engine": [{"file": "a.ogg", "rpm": 900}], "traffic": {"file": "t.ogg"}})
    assert p.engine[0].rpm == 900 and p.traffic == "t.ogg" and p.ambience is None
    with pytest.raises(ValueError):
        parse_pack("x", {"engine": [{"file": "a.ogg", "rpm": 0}]})


def test_traffic_quieter_when_far_and_silent_beyond_range():
    near = voice(Source(10, 0, 14), CFG)
    far = voice(Source(CFG.traffic_hear_m * 0.8, 0, 14), CFG)
    assert sum(near) > sum(far) > 0
    assert voice(Source(CFG.traffic_hear_m, 0, 14), CFG) == (0.0, 0.0)


def test_traffic_pans_towards_the_car():
    left, right = voice(Source(20, -90, 10), CFG)
    assert left > right
    left, right = voice(Source(20, 90, 10), CFG)
    assert right > left


def test_nearest_cars_get_the_voices():
    cars = [Source(d, 0, 10) for d in (90, 10, 50, 30, 70, 20, 40, 60)]
    out = voices(cars, CFG)
    assert len(out) == CFG.traffic_voices
    assert sum(out[0]) > sum(out[-1])
    few = voices(cars[:2], dataclasses.replace(CFG, traffic_voices=4))
    assert few[2:] == [(0.0, 0.0)] * 2
