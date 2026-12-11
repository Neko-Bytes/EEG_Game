from shocksim.config import GameConfig, PlayerSettings
from shocksim.core.game_settings import FPS_WARNING, RECOMMENDED, SettingsModel

GAME = GameConfig(["ClearNoon", "WetNoon"], 40, 10, 60, 2, 5, 10, 2, 20)
MODEL = SettingsModel(GAME, ["city", "highway"])
START = PlayerSettings("city", "ClearNoon", 10, 2, 20)


def test_rows_mark_recommended_and_warn_above_smooth():
    rows = MODEL.rows(START)
    assert [r.label for r in rows] == ["Start in", "Weather", "Cars", "Bikes", "People"]
    assert all(r.note == RECOMMENDED for r in rows[2:])
    more = MODEL.change(START, 2, +1)
    assert more.vehicles == 12
    assert MODEL.rows(more)[2].note == FPS_WARNING
    assert MODEL.rows(MODEL.change(START, 2, -1))[2].note == ""


def test_lists_wrap_and_counts_stop_at_their_limits():
    assert MODEL.change(START, 0, +1).start_place == "highway"
    assert MODEL.change(START, 0, -1).start_place == "highway"
    assert MODEL.change(START, 1, +1).weather == "WetNoon"
    p = START
    for _ in range(20):
        p = MODEL.change(p, 4, +1)
    assert p.walkers == 60
    for _ in range(20):
        p = MODEL.change(p, 3, -1)
    assert p.cyclists == 0


def test_an_unknown_weather_moves_to_a_listed_one():
    odd = PlayerSettings("city", "HardRainNight", 10, 2, 20)
    assert MODEL.change(odd, 1, +1).weather == "ClearNoon"
