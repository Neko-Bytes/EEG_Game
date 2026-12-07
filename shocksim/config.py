"""Typed settings loaded from config/session.yaml and config/events.yaml.

Each YAML section maps to one dataclass below. Field names include their unit
(_s, _m, _px, _deg). Every dataclass may define validate() for range checks;
a bad value stops the program at start with the file and key in the message.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from .core.markers import CATCH
from .core.typed import ConfigError, from_dict, require

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_DIR = REPO_ROOT / "config"


@dataclass(frozen=True)
class CarlaConfig:
    host: str
    port: int
    timeout_s: float
    map: str
    fixed_delta_s: float
    traffic_manager_port: int

    def validate(self) -> None:
        require(0 < self.port < 65536, "port: must be 1-65535")
        require(self.timeout_s > 0, "timeout_s: must be positive")
        require(0.005 <= self.fixed_delta_s <= 0.1, "fixed_delta_s: must be 0.005-0.1 (10-200 Hz)")

    @property
    def target_fps(self) -> float:
        return 1.0 / self.fixed_delta_s


@dataclass(frozen=True)
class DisplayConfig:
    width_px: int
    height_px: int
    fullscreen: bool
    fov_deg: float
    photodiode_enabled: bool
    photodiode_size_px: int
    photodiode_corner: Literal["top_left", "top_right", "bottom_left", "bottom_right"]
    show_speed: bool

    def validate(self) -> None:
        require(self.width_px >= 640 and self.height_px >= 480, "display must be at least 640x480")
        require(30 <= self.fov_deg <= 150, "fov_deg: must be 30-150")
        require(self.photodiode_size_px >= 10, "photodiode_size_px: must be at least 10")


@dataclass(frozen=True)
class ControlsConfig:
    device: Literal["g923", "keyboard"]
    steer_axis: int
    throttle_axis: int
    brake_axis: int
    pedal_released_value: float
    pedal_pressed_value: float
    steer_deadzone: float
    keyboard_steer_rate_per_s: float

    def validate(self) -> None:
        for name in ("steer_axis", "throttle_axis", "brake_axis"):
            require(getattr(self, name) >= 0, f"{name}: must be >= 0")
        require(
            self.pedal_released_value != self.pedal_pressed_value,
            "pedal_released_value and pedal_pressed_value must differ",
        )
        require(0 <= self.steer_deadzone < 0.5, "steer_deadzone: must be 0-0.5")
        require(self.keyboard_steer_rate_per_s > 0, "keyboard_steer_rate_per_s: must be positive")


@dataclass(frozen=True)
class EgoConfig:
    blueprint: str
    spawn_point: int
    color: str
    camera_x_m: float
    camera_y_m: float
    camera_z_m: float
    camera_pitch_deg: float

    def validate(self) -> None:
        require(self.blueprint.startswith("vehicle."), "blueprint: must start with 'vehicle.'")
        require(self.spawn_point >= 0, "spawn_point: must be >= 0")
        parts = self.color.split(",")
        require(
            len(parts) == 3 and all(p.strip().isdigit() and int(p) <= 255 for p in parts),
            "color: must look like '20,20,20'",
        )


@dataclass(frozen=True)
class TrafficConfig:
    vehicles: int
    walkers: int
    seed: int

    def validate(self) -> None:
        require(self.vehicles >= 0 and self.walkers >= 0, "vehicles/walkers must be >= 0")


@dataclass(frozen=True)
class PhasesConfig:
    baseline_eyes_closed_s: float
    baseline_eyes_open_s: float
    practice_s: float
    blocks: int
    block_s: float

    def validate(self) -> None:
        require(self.blocks >= 1, "blocks: must be at least 1")
        require(self.block_s > 0, "block_s: must be positive")
        for name in ("baseline_eyes_closed_s", "baseline_eyes_open_s", "practice_s"):
            require(getattr(self, name) >= 0, f"{name}: must be >= 0")


@dataclass(frozen=True)
class ScheduleConfig:
    slots_per_block: int
    catch_per_block: int
    min_gap_s: float
    event_types: list[str]

    def validate(self) -> None:
        require(self.slots_per_block >= 1, "slots_per_block: must be at least 1")
        require(
            0 <= self.catch_per_block < self.slots_per_block,
            "catch_per_block: must be 0 to slots_per_block - 1",
        )
        require(self.min_gap_s >= 0, "min_gap_s: must be >= 0")
        require(len(self.event_types) >= 2, "event_types: list at least two event types")
        require(len(set(self.event_types)) == len(self.event_types), "event_types: duplicates")
        require(CATCH not in self.event_types, f"event_types: {CATCH!r} is reserved")


@dataclass(frozen=True)
class RecordingConfig:
    lsl: bool
    csv: bool
    data_dir: str

    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else REPO_ROOT / p


@dataclass(frozen=True)
class SessionConfig:
    carla: CarlaConfig
    display: DisplayConfig
    controls: ControlsConfig
    ego: EgoConfig
    traffic: TrafficConfig
    session: PhasesConfig
    schedule: ScheduleConfig
    recording: RecordingConfig


@dataclass(frozen=True)
class AppConfig:
    """Everything the program needs, loaded once at start."""

    session: SessionConfig
    events: dict[str, dict[str, Any]]  # raw per-event params, checked by events/registry.py


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"{path}: file not found")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: top level must be a mapping")
    return data


def load_config(config_dir: Path | None = None) -> AppConfig:
    config_dir = Path(config_dir or DEFAULT_CONFIG_DIR)
    session_path = config_dir / "session.yaml"
    events_path = config_dir / "events.yaml"

    try:
        session = from_dict(SessionConfig, _read_yaml(session_path))
    except ConfigError as exc:
        raise ConfigError(f"{session_path.name}: {exc}") from None

    events_raw = _read_yaml(events_path)
    for name, params in events_raw.items():
        if not isinstance(params, dict):
            raise ConfigError(f"{events_path.name}: {name}: expected a mapping of parameters")
    return AppConfig(session=session, events=events_raw)
