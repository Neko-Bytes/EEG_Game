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
    chosen = PlayerSettings("highway", "ClearSunset", 6, 1, 10)
    save_player(chosen, config_dir)
    assert load_player(cfg, config_dir) == chosen
    applied = chosen.apply(cfg).session
    assert applied.ego.start_place == "highway"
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


def test_an_impossible_choice_is_reported(config_dir: Path) -> None:
    cfg = load_config(config_dir)
    (config_dir / PLAYER_FILE).write_text("start_place: moon\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="player.yaml"):
        load_player(cfg, config_dir)
