import dataclasses

from shocksim.config import PlayerSettings, load_config
from shocksim.core.launcher_model import (
    OK,
    WARN,
    Choice,
    LauncherModel,
    Slider,
    nice_name,
)

CFG = load_config()
MODEL = LauncherModel(CFG)


def test_picking_a_map_brings_its_own_start_and_traffic_and_keeps_the_rest():
    start = dataclasses.replace(
        PlayerSettings.defaults(CFG, "Town10HD"), weather="ClearSunset", brake_strength_pct=70
    )
    big = MODEL.change(start, "map", "Town12")
    town12 = PlayerSettings.defaults(CFG, "Town12")
    assert big.map == "Town12"
    assert (big.start_place, big.vehicles, big.walkers) == (
        town12.start_place,
        town12.vehicles,
        town12.walkers,
    )
    assert big.weather == "ClearSunset" and big.brake_strength_pct == 70  # kept
    assert MODEL.change(big, "map", "Town12") is big


def test_start_places_follow_the_map():
    for key in CFG.maps:
        p = PlayerSettings.defaults(CFG, key)
        drive = dict(MODEL.tabs(p))["Drive"]
        places = next(c for c in drive if c.key == "start_place")
        assert isinstance(places, Choice)
        assert [v for v, _ in places.options] == list(
            CFG.with_map(key).session.ego.start_places_xy_m
        )


def test_traffic_notes_mark_recommended_and_warn_above():
    p = PlayerSettings.defaults(CFG)
    assert MODEL.note(p, "vehicles") == ("Recommended", OK)
    more = MODEL.change(p, "vehicles", p.vehicles + 2)
    text, level = MODEL.note(more, "vehicles")
    assert level == WARN and str(p.vehicles) in text
    assert MODEL.problems(more) == [text]
    assert MODEL.note(MODEL.change(p, "vehicles", 0), "vehicles")[1] == OK
    assert MODEL.problems(MODEL.recommended(more)) == []


def test_every_setting_key_exists_and_sliders_fit_the_defaults():
    fields = {f.name for f in dataclasses.fields(PlayerSettings)}
    for key in CFG.maps:
        p = PlayerSettings.defaults(CFG, key)
        for _, controls in MODEL.tabs(p):
            for c in controls:
                assert c.key in fields
                if isinstance(c, Slider):
                    assert c.low <= getattr(p, c.key) <= c.high


def test_brake_note_says_where_full_braking_starts():
    p = MODEL.change(PlayerSettings.defaults(CFG), "brake_strength_pct", 100)
    assert MODEL.note(p, "brake_strength_pct")[0].startswith("Full brake at 30%")


def test_slow_weather_warns_and_names_read_well():
    p = MODEL.change(PlayerSettings.defaults(CFG), "weather", "ClearNight")
    assert MODEL.note(p, "weather")[1] == WARN
    assert nice_name("SoftRainNoon") == "Soft rain, noon"
    assert nice_name("old town") == "Old town"
