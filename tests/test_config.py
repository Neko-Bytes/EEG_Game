import shutil
from pathlib import Path

import pytest
import yaml

from shocksim.config import DEFAULT_CONFIG_DIR, load_config
from shocksim.core.typed import ConfigError


def _copy_config(tmp_path: Path) -> Path:
    dst = tmp_path / "config"
    shutil.copytree(DEFAULT_CONFIG_DIR, dst)
    return dst


def _edit(cfg_dir: Path, fn) -> None:
    path = cfg_dir / "session.yaml"
    data = yaml.safe_load(path.read_text())
    fn(data)
    path.write_text(yaml.safe_dump(data))


def test_repo_config_loads():
    cfg = load_config()
    assert cfg.session.carla.port == 2000
    assert 29 < cfg.session.carla.target_fps < 31  # 30 Hz: decided 2026-12-07
    assert "lead_brake" in cfg.session.schedule.event_types


def test_unknown_key_is_rejected(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d, lambda data: data["display"].update(widht_px=100))
    with pytest.raises(ConfigError, match="widht_px"):
        load_config(d)


def test_missing_key_is_rejected(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d, lambda data: data["carla"].pop("port"))
    with pytest.raises(ConfigError, match="carla.port: missing"):
        load_config(d)


def test_wrong_type_is_rejected(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d, lambda data: data["traffic"].update(vehicles="many"))
    with pytest.raises(ConfigError, match="traffic.vehicles"):
        load_config(d)


def test_range_check(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d, lambda data: data["schedule"].update(catch_per_block=6))
    with pytest.raises(ConfigError, match="catch_per_block"):
        load_config(d)


def test_literal_choice(tmp_path):
    d = _copy_config(tmp_path)
    _edit(d, lambda data: data["controls"].update(device="g29"))
    with pytest.raises(ConfigError, match="controls.device"):
        load_config(d)
