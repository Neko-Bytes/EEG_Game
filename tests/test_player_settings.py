import shutil
from pathlib import Path

import pytest

from shocksim.config import (
    DEFAULT_CONFIG_DIR,
    PLAYER_FILE,
    ConfigError,
    PlayerSettings,
    load_config,
    load_player,
    save_player,
)


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    for name in ("session.yaml", "events.yaml"):
        shutil.copy(Path(DEFAULT_CONFIG_DIR) / name, tmp_path / name)
    return tmp_path


def test_without_a_file_the_defaults_come_from_session_yaml(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    assert load_player(cfg, config_dir) == PlayerSettings.defaults(cfg)


def test_saved_choices_round_trip_and_apply(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    chosen = PlayerSettings(
        "Town12",
        "highway",
        "ClearSunset",
        6,
        1,
        10,
        4,
        60,
        "keyboard",
        False,
        True,
        "test",
        50,
        50,
        50,
        50,
        50,
        50,
        "synth",
    )
    save_player(chosen, config_dir)
    assert load_player(cfg, config_dir) == chosen
    applied = chosen.apply(cfg).session
    assert applied.ego.start_place == "highway"
    assert applied.free_events.mode == "off"  # Town12 has no accident events
    assert applied.carla.weather == "ClearSunset"
    assert (applied.traffic.vehicles, applied.traffic.cyclists, applied.traffic.walkers) == (
        6,
        1,
        10,
    )


def test_a_partial_file_keeps_the_other_defaults(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    (config_dir / PLAYER_FILE).write_text("weather: CloudyNoon\nunknown_key: 1\n", encoding="utf-8")
    player = load_player(cfg, config_dir)
    assert player.weather == "CloudyNoon"
    assert player.start_place == cfg.session.ego.start_place


def test_an_impossible_choice_falls_back_to_the_defaults(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    (config_dir / PLAYER_FILE).write_text("map: Town12\nvehicles: -5\n", encoding="utf-8")
    assert load_player(cfg, config_dir) == PlayerSettings.defaults(cfg, "Town12")


def test_a_file_from_the_old_menu_keeps_only_map_independent_choices(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    old = "start_place: city\nvehicles: 10\nweather: ClearNight\n"
    (config_dir / PLAYER_FILE).write_text(old, encoding="utf-8")
    player = load_player(cfg, config_dir)
    assert player.weather == "ClearNight"
    assert player.start_place == PlayerSettings.defaults(cfg).start_place
    assert player.vehicles == PlayerSettings.defaults(cfg).vehicles


def test_each_map_brings_its_own_defaults(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    small = PlayerSettings.defaults(cfg, "Town10HD")
    big = PlayerSettings.defaults(cfg, "Town12")
    assert small.map == "Town10HD" and big.map == "Town12"
    assert small.start_place in cfg.with_map("Town10HD").session.ego.start_places_xy_m
    applied = small.apply(cfg).session
    assert applied.carla.map == "Town10HD_Opt"
    assert applied.traffic.recycle_far_m == 0  # whole-map traffic: no bubble
    assert big.apply(cfg).session.traffic.recycle_far_m > 0


def test_a_saved_map_that_is_gone_falls_back_to_the_default(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    (config_dir / PLAYER_FILE).write_text("map: Town99\nstart_place: x\n", encoding="utf-8")
    assert load_player(cfg, config_dir) == PlayerSettings.defaults(cfg)


def test_a_map_profile_with_an_unknown_key_is_reported(config_dir: Path) -> None:
    path = config_dir / "session.yaml"
    text = path.read_text(encoding="utf-8").replace(
        "carla: {map: Town12,", "carla: {map: Town12, mapp: 1,"
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="maps.Town12"):
        load_config(config_dir)
