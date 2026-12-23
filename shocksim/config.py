"""Typed settings loaded from config/session.yaml and config/events.yaml.

Each YAML section maps to one dataclass below. Field names include their unit
(_s, _m, _px, _deg). Every dataclass may define validate() for range checks;
a bad value stops the program at start with the file and key in the message.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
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
    weather: str  # name of a carla.WeatherParameters preset, e.g. ClearNoon
    streaming_settle_frames: int  # steps after placing the car before spawning traffic
    map_load_timeout_s: float  # loading a big map takes much longer than normal calls
    cleanup_timeout_s: float  # used while tidying up after a drive
    map: str
    fixed_delta_s: float
    traffic_manager_port: int
    server_quality: Literal["Low", "Medium", "High", "Epic"]  # used by tools/start_carla.py
    smooth_threshold_fps: float  # run log reports the share of frames at this rate or faster
    stall_warn_s: float  # a frame whose work takes longer is logged at once

    def validate(self) -> None:
        require(0 < self.port < 65536, "port: must be 1-65535")
        require(self.timeout_s > 0, "timeout_s: must be positive")
        require(0.005 <= self.fixed_delta_s <= 0.1, "fixed_delta_s: must be 0.005-0.1 (10-200 Hz)")
        require(self.smooth_threshold_fps > 0, "smooth_threshold_fps: must be positive")
        require(self.stall_warn_s > 0, "stall_warn_s: must be positive")

    @property
    def target_fps(self) -> float:
        return 1.0 / self.fixed_delta_s


@dataclass(frozen=True)
class DisplayConfig:
    width_px: int
    height_px: int
    fullscreen: bool
    fov_deg: float
    dlss_enabled: bool  # CARLA camera renders smaller and upscales with DLSS (RTX cards)
    dlss_screen_pct: float  # render size in % of the display size when DLSS is on
    photodiode_enabled: bool
    photodiode_size_px: int
    photodiode_corner: Literal["top_left", "top_right", "bottom_left", "bottom_right"]
    show_speed: bool

    def validate(self) -> None:
        require(self.width_px >= 640 and self.height_px >= 480, "display must be at least 640x480")
        require(30 <= self.fov_deg <= 150, "fov_deg: must be 30-150")
        require(25 <= self.dlss_screen_pct <= 100, "dlss_screen_pct: must be 25-100")
        require(self.photodiode_size_px >= 10, "photodiode_size_px: must be at least 10")


@dataclass(frozen=True)
class ControlsConfig:
    """Raw axis values come from tools/calibrate_wheel.py, which writes them into session.yaml."""

    device: Literal["g923", "keyboard"]
    steer_axis: int
    throttle_axis: int
    brake_axis: int
    steer_center_value: float
    steer_left_value: float  # raw value at full left lock
    steer_right_value: float  # raw value at full right lock
    wheel_range_deg: float  # G HUB Operating Range; must match what G HUB is set to
    throttle_released_value: float
    throttle_pressed_value: float
    brake_released_value: float
    brake_pressed_value: float  # raw value at the driver's emergency-stop press
    throttle_gamma: float
    brake_gamma: float
    steer_deadzone: float
    keyboard_steer_rate_per_s: float

    def validate(self) -> None:
        for name in ("steer_axis", "throttle_axis", "brake_axis"):
            require(getattr(self, name) >= 0, f"{name}: must be >= 0")
        for pedal in ("throttle", "brake"):
            require(
                getattr(self, f"{pedal}_released_value") != getattr(self, f"{pedal}_pressed_value"),
                f"{pedal}_released_value and {pedal}_pressed_value must differ",
            )
        require(
            self.steer_left_value != self.steer_center_value != self.steer_right_value,
            "steer_left_value, steer_center_value and steer_right_value must differ",
        )
        for name in ("throttle_gamma", "brake_gamma"):
            require(0.2 <= getattr(self, name) <= 5, f"{name}: must be 0.2-5 (1 = linear)")
        require(180 <= self.wheel_range_deg <= 1080, "wheel_range_deg: must be 180-1080")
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
    max_steer_angle_deg: float  # front road-wheel angle at full lock (real cars ~30-40)
    steer_reduction_at_speed: bool  # false = same steering at every speed (1:1 with the wheel)
    max_brake_torque_nm: float  # per wheel at full brake

    def validate(self) -> None:
        require(10 <= self.max_steer_angle_deg <= 80, "max_steer_angle_deg: must be 10-80")
        require(200 <= self.max_brake_torque_nm <= 5000, "max_brake_torque_nm: must be 200-5000")
        require(self.blueprint.startswith("vehicle."), "blueprint: must start with 'vehicle.'")
        require(self.spawn_point >= 0, "spawn_point: must be >= 0")
        parts = self.color.split(",")
        require(
            len(parts) == 3 and all(p.strip().isdigit() and int(p) <= 255 for p in parts),
            "color: must look like '20,20,20'",
        )


@dataclass(frozen=True)
class SignalConfig:
    enabled: bool  # False = CARLA's own light timers
    seed: int  # same seed = same lights red or green for every participant
    red_probability: float  # chance that a light the driver reaches is red (0-1)
    min_greens_between_reds: int  # at least this many green lights between two red ones
    decide_distance_m: float  # a light is picked when its stop line is this far ahead
    heading_tolerance_deg: (
        float  # stop line counts only if its cars drive this close to our heading
    )
    lateral_tolerance_m: float  # ...and it lies at most this far to the side of the driver's path
    release_behind_m: float  # the light goes back to its normal cycle this far behind the driver
    stop_zone_m: float  # a red is waited out within this distance of the stop line
    stopped_speed_mps: float  # at or below this speed the driver counts as stopped
    red_hold_s: float  # a red lasts this long after the driver has stopped at it
    red_max_s: float  # a red never lasts longer than this
    step_every_s: float  # how often the lights are checked

    def validate(self) -> None:
        require(0 <= self.red_probability <= 1, "red_probability: must be 0-1")
        require(self.min_greens_between_reds >= 0, "min_greens_between_reds: must be >= 0")
        require(
            self.decide_distance_m > self.stop_zone_m > 0,
            "decide_distance_m must exceed stop_zone_m",
        )
        require(self.red_max_s > self.red_hold_s >= 0, "red_max_s must exceed red_hold_s")
        require(self.step_every_s > 0, "step_every_s: must be > 0")


@dataclass(frozen=True)
class TrafficConfig:
    vehicles: int
    cyclists: int
    walkers: int
    seed: int
    vehicle_types: list[str]  # CARLA base_type values: car, van, truck, bus, motorcycle
    exclude_vehicles: list[str]  # blueprint name parts kept out of traffic (event vehicles)
    min_spawn_distance_m: float  # nothing spawns closer to the driver's car than this
    max_spawn_distance_m: float  # 0 = whole map; on large maps keep traffic near the driver
    speed_difference_pct: float  # cars drive this % below the speed limit (negative = faster)
    follow_distance_m: float
    cyclist_speed_difference_pct: float
    cyclist_lane_offset_m: float  # + = towards the right edge of the lane
    hybrid_physics_radius_m: float  # 0 = off; cars further away skip full physics
    walker_cross_factor: float  # share of pedestrians that cross roads (0-1)
    walker_speed_min_mps: float
    walker_speed_max_mps: float
    walker_walking_min_m: float  # a moved person must cover this by the next round
    walker_restarts: int  # extra start() tries for a moved person that does not walk
    walker_move_height_m: float  # drop height when the bubble moves a person
    walker_spawn_height_m: float  # spawn above the pavement; at ground level spawns collide
    walker_settle_frames: int  # world steps between creating walker AIs and starting them
    walker_search_draws: int  # random pavement points tried when looking for nearby ones
    recycle_far_m: float  # big maps: traffic further than this is moved near the driver; 0 = off
    recycle_min_m: float  # ...to a free spot at least this far from the driver (out of sight)
    recycle_max_m: float  # ...and at most this far
    recycle_clearance_m: float  # a spot must be this far from every other car or person
    recycle_every_s: float  # how often the far traffic is checked
    recycle_max_per_round: int  # moves per check (few, so no frame hitch)
    walker_recycle_far_m: float  # people further than this are moved (they walk slowly)
    walker_recycle_max_m: float  # ...to a navmesh point at most this far from the driver
    walker_pool_capacity: int  # navmesh points kept for moving people
    nav_sample_every_s: float  # one ~10 ms navmesh draw this often while driving
    view_margin_deg: float  # added to half the camera FOV: traffic never appears inside it

    def validate(self) -> None:
        for name in ("vehicles", "cyclists", "walkers"):
            require(getattr(self, name) >= 0, f"{name}: must be >= 0")
        require(len(self.vehicle_types) >= 1, "vehicle_types: list at least one type")
        require(self.min_spawn_distance_m >= 0, "min_spawn_distance_m: must be >= 0")
        require(
            self.max_spawn_distance_m == 0 or self.max_spawn_distance_m > self.min_spawn_distance_m,
            "max_spawn_distance_m: must be 0 (whole map) or above min_spawn_distance_m",
        )
        require(-100 < self.speed_difference_pct < 100, "speed_difference_pct: must be -100..100")
        require(0 <= self.cyclist_speed_difference_pct < 100, "cyclist_speed_difference_pct: 0-100")
        require(self.follow_distance_m >= 0, "follow_distance_m: must be >= 0")
        require(self.hybrid_physics_radius_m >= 0, "hybrid_physics_radius_m: must be >= 0")
        require(0 <= self.walker_cross_factor <= 1, "walker_cross_factor: must be 0-1")
        require(
            0 < self.walker_speed_min_mps <= self.walker_speed_max_mps,
            "walker_speed_min_mps must be positive and not above walker_speed_max_mps",
        )
        require(self.walker_spawn_height_m >= 0, "walker_spawn_height_m: must be >= 0")
        require(self.walker_settle_frames >= 1, "walker_settle_frames: must be at least 1")
        if self.recycle_far_m > 0:
            require(
                0 < self.recycle_min_m < self.recycle_max_m <= self.recycle_far_m,
                "recycle: need 0 < recycle_min_m < recycle_max_m <= recycle_far_m",
            )
            require(self.recycle_every_s > 0, "recycle_every_s: must be positive")
            require(self.recycle_max_per_round >= 1, "recycle_max_per_round: must be >= 1")
            require(
                self.recycle_min_m < self.walker_recycle_max_m <= self.walker_recycle_far_m,
                "need recycle_min_m < walker_recycle_max_m <= walker_recycle_far_m",
            )
            require(self.walker_pool_capacity >= 1, "walker_pool_capacity: must be >= 1")
            require(self.nav_sample_every_s > 0, "nav_sample_every_s: must be positive")
        require(0 <= self.view_margin_deg < 90, "view_margin_deg: must be 0-90")
        require(self.walker_search_draws >= 1, "walker_search_draws: must be at least 1")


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
class TrafficModelConfig:
    """Our own traffic (core/lanes.py, core/car_control.py), not CARLA's Traffic Manager."""

    default_speed_limit_mps: float  # roads that state no limit
    lane_point_every_m: float  # how finely lane centre lines are read from the map
    conflict_width_m: float  # junction lanes closer than this cannot be used at once
    min_gap_m: float  # to the car in front when standing
    time_gap_s: float  # to the car in front when driving
    max_accel_mps2: float
    comfort_brake_mps2: float
    lookahead_min_m: float  # cars always look and plan at least this far
    slow_down_mps2: float  # gentle braking before bends and lower limits
    must_stop_brake_mps2: float  # a light turning red is ignored if stopping needs more
    crawl_mps: float  # slower than this counts as standing
    participant_claim_s: float  # the participant this close to a junction goes first
    participant_claim_m: float  # ...or this near, also when standing
    participant_patience_s: float  # standing longer than this: traffic may go again
    max_side_accel_mps2: float  # sets the speed in bends
    bend_span_m: float  # bends are measured over this length
    aim_min_m: float  # steering aims at least this far ahead...
    aim_time_s: float  # ...plus this many seconds of driving
    throttle_per_mps2: float
    brake_per_mps2: float
    speed_gain_per_s: float  # corrects the error between wanted and real speed
    max_steer_change_per_s: float  # share of full lock per second
    hold_brake: float  # brake pedal while standing (0-1)

    def validate(self) -> None:
        for f in fields(self):
            require(getattr(self, f.name) > 0, f"{f.name}: must be > 0")
        require(self.hold_brake <= 1, "hold_brake: must be at most 1")
        require(
            self.must_stop_brake_mps2 > self.comfort_brake_mps2,
            "must_stop_brake_mps2: must be above comfort_brake_mps2",
        )


@dataclass(frozen=True)
class SessionConfig:
    carla: CarlaConfig
    display: DisplayConfig
    controls: ControlsConfig
    ego: EgoConfig
    traffic: TrafficConfig
    signals: SignalConfig
    traffic_model: TrafficModelConfig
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


def set_yaml_values(text: str, section: str, values: dict[str, Any]) -> str:
    """Replace `key: value` lines inside one top-level section of a YAML file, keeping
    comments and layout. Used by tools/calibrate_wheel.py to save measured values.

    Raises ConfigError if the section or a key is missing (nothing is added silently).
    """
    lines = text.splitlines(keepends=True)
    try:
        start = next(i for i, ln in enumerate(lines) if ln.rstrip() == f"{section}:")
    except StopIteration:
        raise ConfigError(f"section {section!r} not found") from None
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i][:1] not in (" ", "\n", "\r", "#")),
        len(lines),
    )
    missing = dict(values)
    for i in range(start + 1, end):
        stripped = lines[i].lstrip(" ")
        indent = lines[i][: len(lines[i]) - len(stripped)]
        key, sep, rest = stripped.partition(":")
        if not sep or key not in missing:
            continue
        old_value, hash_, comment = rest.partition("#")
        new_value = str(missing.pop(key))
        pad = " " * max(1, len(old_value) - len(new_value) - 1) if hash_ else ""
        newline = "\n" if lines[i].endswith("\n") else ""
        lines[i] = f"{indent}{key}: {new_value}{pad}{hash_}{comment.rstrip()}{newline}"
    if missing:
        raise ConfigError(f"{section}: keys not found: {sorted(missing)}")
    return "".join(lines)
