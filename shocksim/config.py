"""Typed settings loaded from config/session.yaml and config/events.yaml.

Each YAML section maps to one dataclass below. Field names include their unit
(_s, _m, _px, _deg). Every dataclass may define validate() for range checks;
a bad value stops the program at start with the file and key in the message.
"""

from __future__ import annotations

import dataclasses
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from .core.markers import CATCH
from .core.response import check_response_table
from .core.typed import ConfigError, from_dict, require

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_DIR = REPO_ROOT / "config"
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CarlaConfig:
    host: str
    port: int
    timeout_s: float
    weather: str  # name of a carla.WeatherParameters preset, e.g. ClearNoon
    min_sun_altitude_deg: (
        float  # a daytime preset with a lower sun gets this height (glare); 0 = off
    )
    streaming_settle_frames: int  # steps after placing the car before spawning traffic
    # big maps (Town12): how far around the car map tiles stay loaded, and how far other
    # actors stay active (CARLA defaults 3000 m / 2000 m); 0 = leave CARLA's value
    tile_stream_distance_m: float
    actor_active_distance_m: float
    # meshes further than this are not drawn (0 = never; anything else makes far pavements
    # and props pop in and out while driving, owner 2026-12-11)
    max_culling_distance_m: float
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
    show_speed: bool  # speed and gear at the bottom of the screen
    hint_s: float  # how long a short hint stays on screen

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
    pedal_deadzone: float  # share of pedal travel at the top that counts as released
    # full brake is reached at this share of the calibrated pedal travel (the G923 brake
    # gets very stiff near the end; sim racers set "brake max" 70-90%)
    brake_full_at: float
    shift_up_button: int  # G923 right paddle: R -> N -> D
    shift_down_button: int  # G923 left paddle: D -> N -> R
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
        require(0.3 <= self.brake_full_at <= 1.0, "brake_full_at: must be 0.3-1.0")
        require(self.shift_up_button != self.shift_down_button, "shift buttons must differ")
        require(0 <= self.steer_deadzone < 0.5, "steer_deadzone: must be 0-0.5")
        require(self.keyboard_steer_rate_per_s > 0, "keyboard_steer_rate_per_s: must be positive")


@dataclass(frozen=True)
class EgoConfig:
    blueprint: str
    start_place: str  # a key of start_places_xy_m, chosen in the game menu
    # where each start place is (map x, y in metres); the car starts at the nearest
    # spawn point outside a junction, facing along the road
    start_places_xy_m: dict[str, list[float]]
    color: str
    camera_x_m: float
    camera_y_m: float
    camera_z_m: float
    camera_pitch_deg: float
    max_steer_angle_deg: float  # front road-wheel angle at full lock (real cars ~30-40)
    steer_reduction_at_speed: bool  # false = same steering at every speed (1:1 with the wheel)
    max_brake_torque_nm: float  # per wheel at full brake
    start_gear: Literal["R", "N", "D"]
    max_shift_speed_kmh: float  # the paddles change gear only below this speed
    # measured [CARLA throttle, share of full acceleration] rows; inverted so the pedal
    # gives proportional acceleration (core/response.py)
    throttle_response: list[list[float]]

    def validate(self) -> None:
        require(10 <= self.max_steer_angle_deg <= 80, "max_steer_angle_deg: must be 10-80")
        require(200 <= self.max_brake_torque_nm <= 5000, "max_brake_torque_nm: must be 200-5000")
        require(self.blueprint.startswith("vehicle."), "blueprint: must start with 'vehicle.'")
        require(
            self.start_place in self.start_places_xy_m,
            f"start_place: must be one of {sorted(self.start_places_xy_m)}",
        )
        require(
            all(len(xy) == 2 for xy in self.start_places_xy_m.values()),
            "start_places_xy_m: each place needs [x, y]",
        )
        problem = check_response_table(self.throttle_response)
        require(problem is None, f"throttle_response: {problem}")
        parts = self.color.split(",")
        require(
            len(parts) == 3 and all(p.strip().isdigit() and int(p) <= 255 for p in parts),
            "color: must look like '20,20,20'",
        )


@dataclass(frozen=True)
class TrafficConfig:
    vehicles: int
    cyclists: int
    walkers: int
    standing_people: int  # people standing in small groups (no AI: cheap)
    seed: int
    vehicle_types: list[str]  # CARLA base_type values: car, van, truck, bus, motorcycle
    exclude_vehicles: list[str]  # blueprint name parts kept out of traffic (event vehicles)
    min_spawn_distance_m: float  # nothing spawns closer to the driver's car than this
    max_spawn_distance_m: float  # 0 = whole map; on large maps keep traffic near the driver
    speed_difference_pct: float  # cars drive this % below the speed limit (negative = faster)
    follow_distance_m: float
    speed_spread_pct: (
        float  # each driver is faster or slower than speed_difference_pct by up to this
    )
    follow_spread_m: float  # ...and keeps a gap that differs by up to this (people are not alike)
    cyclist_speed_difference_pct: float
    cyclist_lane_offset_m: float  # + = towards the right edge of the lane
    hybrid_physics_radius_m: float  # 0 = off; cars further away skip full physics
    walker_cross_factor: float  # share of pedestrians that cross roads (0-1)
    walker_speed_min_mps: float
    walker_speed_max_mps: float
    walker_walking_min_m: float  # a moved person must cover this by the next round
    walker_restarts: int  # extra start() tries for a moved person that does not walk
    walker_spawn_height_m: float  # spawn above the pavement; at ground level spawns collide
    walker_settle_frames: int  # world steps between creating walker AIs and starting them
    walker_search_draws: int  # random pavement points tried when looking for nearby ones
    recycle_far_m: float  # big maps: traffic further than this is moved near the driver; 0 = off
    recycle_min_m: float  # ...to a free spot at least this far from the driver (out of sight)
    recycle_max_m: float  # ...and at most this far
    ahead_step_m: float  # big maps: road spots are also made along the road ahead, this far apart
    appear_far_m: float  # traffic may appear in view this far from the driver (a dot at 300 m)
    recycle_clearance_m: float  # a spot must be this far from every other car or person
    recycle_every_s: float  # how often the far traffic is checked
    recycle_max_per_round: int  # moves per check (few, so no frame hitch)
    walker_recycle_far_m: float  # people further than this are moved (they walk slowly)
    walker_recycle_max_m: float  # ...to a navmesh point at most this far from the driver
    walker_pool_capacity: int  # navmesh points kept for moving people
    nav_sample_every_s: float  # one ~10 ms navmesh draw this often while driving
    traffic_settle_frames: int  # world steps after the first spawn, before the first picture
    sight_rays_per_round: int  # line-of-sight tests per bubble round (~5.5 ms each)
    sight_target_height_m: float  # rays aim at this height above a spot (a car's roof)
    sight_margin_m: float  # hits this close to the spot do not count (the spot's own kerb)
    occluder_labels: list[str]  # CARLA semantic labels that hide what is behind them
    view_margin_deg: float  # added to half the camera FOV: traffic never appears inside it
    mirror_margin_deg: float  # same for what the mirrors see behind the car
    standing_group_max: int  # standing people come in groups of 1..this
    standing_spacing_m: float  # distance between people in a group
    stuck_after_s: float  # a car standing still this long (not at a red light) is moved away
    moved_check_s: float  # a moved car must have driven off within this time (log counts it)
    moved_drive_min_m: float  # ...by at least this far
    still_speed_mps: float  # slower than this counts as standing still
    stuck_min_distance_m: float  # stuck cars nearer to the driver than this stay (you see them)
    queue_look_m: float  # a still car with a red light this far ahead is queueing, not stuck
    move_lift_m: float  # moved cars are put this far above the road (no drop, no clipping)
    box_every_s: float  # how often the rule looks at the cars
    audit_range_m: float  # traffic audit: abrupt stops are logged for cars this near the driver
    audit_from_mps: float  # an abrupt stop = from at least this speed...
    audit_within_s: float  # ...to a standstill within this time
    audit_queue_gap_m: float  # a car this close ahead explains a stop (queue)
    audit_walker_m: float  # a person this close explains a stop
    box_look_m: float  # "do not block the box": watch junctions this far ahead of a car
    box_pocket_m: float  # a car may not enter if this much of the exit lane is full of slow cars
    box_radius_m: float  # a slow car within this distance of the pocket's centre line blocks it
    box_slow_mps: float  # cars slower than this count as queueing
    box_brake_mps2: float  # braking assumed when deciding whether a car can still stop
    box_margin_m: float  # stop at least this far before the junction
    box_max_hold_s: float  # a car is held at most this long (gridlock always dissolves)
    box_cooldown_s: float  # ...then it may not be held again for this long

    def validate(self) -> None:
        for name in ("vehicles", "cyclists", "walkers", "standing_people"):
            require(getattr(self, name) >= 0, f"{name}: must be >= 0")
        require(self.standing_group_max >= 1, "standing_group_max: must be >= 1")
        require(self.standing_spacing_m > 0, "standing_spacing_m: must be positive")
        require(self.stuck_after_s > 0, "stuck_after_s: must be positive")
        require(self.moved_check_s > 0, "moved_check_s: must be positive")
        require(self.still_speed_mps > 0, "still_speed_mps: must be positive")
        require(self.box_look_m >= 0, "box_look_m: must be >= 0 (0 = rule off)")
        require(self.box_every_s > 0, "box_every_s: must be positive")
        require(self.box_brake_mps2 > 0, "box_brake_mps2: must be positive")
        require(self.box_max_hold_s > 0, "box_max_hold_s: must be positive")
        require(0 <= self.move_lift_m <= 1, "move_lift_m: must be 0-1")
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
        # the ring is also used for moving stuck cars, so it is checked on every map
        require(
            0 < self.recycle_min_m < self.recycle_max_m,
            "recycle: need 0 < recycle_min_m < recycle_max_m",
        )
        require(self.recycle_every_s > 0, "recycle_every_s: must be positive")
        require(self.recycle_max_per_round >= 1, "recycle_max_per_round: must be >= 1")
        require(self.walker_pool_capacity >= 1, "walker_pool_capacity: must be >= 1")
        require(self.nav_sample_every_s > 0, "nav_sample_every_s: must be positive")
        if self.recycle_far_m > 0:
            require(
                self.recycle_max_m <= self.recycle_far_m,
                "recycle: need recycle_max_m <= recycle_far_m",
            )
            require(
                self.recycle_min_m < self.walker_recycle_max_m <= self.walker_recycle_far_m,
                "need recycle_min_m < walker_recycle_max_m <= walker_recycle_far_m",
            )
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
    lsl: bool  # send markers, details and telemetry over LSL (LabRecorder puts them in the XDF)
    csv: bool  # write the same to files in a folder per drive
    data_dir: str
    marker_stream: str  # LSL stream names; the laptop's LabRecorder setup expects the first
    log_stream: str  # one JSON line per marker with all its details, same timestamp
    telemetry_stream: str
    source_id: str
    telemetry_every_frames: int  # 1 = every frame (30 Hz)
    marker_offset_s: float  # added to marker timestamps; set after the photodiode timing test
    incidents: bool  # log collisions, hard braking, red lights (a collision sensor on the car)
    lane_sensor: bool  # solid-line crossings need a CARLA lane-invasion sensor (costs server time)
    hard_brake_mps2: float  # braking harder than this is logged as HARD_BRAKE
    hard_brake_min_kmh: float
    incident_cooldown_s: float  # the same kind of incident is not logged again within this
    event_aftermath_s: float  # a collision this long after a shock event ends is blamed on it
    collision_merge_s: float  # hits of the same object within this count as one collision
    status_poll_s: float  # the launcher/menu LSL indicator looks for the EEG stream this often

    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else REPO_ROOT / p


@dataclass(frozen=True)
class FreeEventsConfig:
    """Accident events in free drive (docs/EVENTS.md): how often and when they may fire."""

    allowed: bool  # False on the big map: no accident events there (micro-sleep recording)
    mode: str  # off | normal | test (the game menu's "Accident events")
    types: list[str]  # event types to rotate through (registered in events/)
    first_s: float  # normal: first event this long after the start
    gap_min_s: float  # normal: time between one event ending and the next starting
    gap_max_s: float
    test_first_s: float  # test mode: the same, much shorter, to try events quickly
    test_gap_min_s: float
    test_gap_max_s: float
    retry_s: float  # conditions not fair (junction, too slow): look again this soon
    min_speed_kmh: float  # an event only fires between these speeds
    max_speed_kmh: float
    clear_ahead_s: float  # ...and when the road this many seconds ahead has no junction, no bend
    clear_ahead_min_m: float  # (but at least this far)
    max_bend_deg: float
    armed_timeout_s: float  # a placed hazard the driver never reaches is dropped after this
    reaction_brake: float  # brake pedal above this after the onset = the driver reacted
    reaction_steer: float  # steering moved this far from where it was at the onset = reacted
    seed: int

    def validate(self) -> None:
        require(self.mode in ("off", "normal", "test"), "mode: off, normal or test")
        require(0 < self.gap_min_s <= self.gap_max_s, "gap_min_s must be positive, <= gap_max_s")
        require(
            0 < self.test_gap_min_s <= self.test_gap_max_s,
            "test_gap_min_s must be positive, <= test_gap_max_s",
        )
        require(self.retry_s > 0, "retry_s: must be positive")
        require(0 <= self.min_speed_kmh < self.max_speed_kmh, "min_speed_kmh < max_speed_kmh")
        require(self.clear_ahead_s > 0 and self.clear_ahead_min_m > 0, "clear_ahead_*: > 0")


@dataclass(frozen=True)
class GameConfig:
    """What the game menu offers. The player's choices are saved in config/player.yaml."""

    default_map: str  # a key of `maps` (used until the player picks one)
    weather_choices: list[str]  # CARLA weather presets offered in Settings
    slow_weathers: list[str]  # presets that cost frame rate (the menu warns)
    vehicles_max: int
    cyclists_max: int
    walkers_max: int
    standing_max: int
    vehicles_step: int
    walkers_step: int
    # per map (maps.<name>.settings.game): measured to keep 30 fps (the menu warns above)
    smooth_vehicles: int
    smooth_cyclists: int
    smooth_walkers: int
    smooth_standing: int

    def validate(self) -> None:
        require(len(self.weather_choices) >= 1, "weather_choices: list at least one preset")
        require(self.vehicles_step >= 1 and self.walkers_step >= 1, "steps must be >= 1")
        for name in ("vehicles", "cyclists", "walkers", "standing"):
            require(
                0 <= getattr(self, f"smooth_{name}") <= getattr(self, f"{name}_max"),
                f"smooth_{name}: must be 0..{name}_max",
            )


@dataclass(frozen=True)
class MapProfile:
    """One map the game offers. `settings` replaces keys of session.yaml's sections
    (e.g. {"carla": {"map": "Town12"}, "traffic": {"vehicles": 28}}) for this map."""

    label: str  # shown in the menu
    about: str  # one line for the menu's tooltip
    settings: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class MirrorView:
    """One mirror: a small rear-facing camera on the car whose picture is flipped (as a
    mirror shows it) and drawn onto the mirror glass seen in the driver view."""

    x_m: float  # camera on the car (x forward, y right, z up, from the car's centre)
    y_m: float
    z_m: float
    yaw_deg: float  # 180 = straight back
    pitch_deg: float
    fov_deg: float
    screen_px: list[int]  # [x, y, width, height] of the glass on the screen (1920 x 1080)
    corner_px: int  # rounded corners of the glass

    def validate(self) -> None:
        require(
            len(self.screen_px) == 4 and min(self.screen_px[2:]) >= 16, "screen_px: [x, y, w, h]"
        )
        require(10 <= self.fov_deg <= 120, "fov_deg: must be 10-120")


@dataclass(frozen=True)
class MirrorsConfig:
    enabled: bool
    every_frames: int  # 1 = a new mirror picture every frame, 2 = every other frame (cheaper)
    views: dict[str, MirrorView]

    def validate(self) -> None:
        require(self.every_frames in (1, 2, 3), "every_frames: must be 1, 2 or 3")

    def rear_half_angle_deg(self) -> float:
        """How far off straight back the mirrors can see (0 = no mirrors)."""
        if not self.enabled or not self.views:
            return 0.0
        return max(abs(180.0 - abs(v.yaw_deg)) + v.fov_deg / 2 for v in self.views.values())


@dataclass(frozen=True)
class SoundConfig:
    """Engine, road and wind, tyre screech and city ambience, made by devices/audio.py
    (synthesised, no sound files) and mixed by core/sound_mix.py. Volumes 0-100."""

    enabled: bool
    master_pct: int
    engine_pct: int
    road_pct: int  # road rumble and wind
    tyres_pct: int
    ambience_pct: int
    traffic_pct: int  # the other cars' engines and tyres (volume 0-100)
    pack: str  # sound pack: "synth" or a folder in assets/sounds (see its pack.yaml)
    traffic_voices: int  # how many nearby cars are heard at once
    traffic_hear_m: float  # cars farther than this are silent
    traffic_refresh_s: float  # how often nearby cars are looked up
    sample_rate_hz: int
    engine_layers_rpm: list[float]  # one engine loop per rpm; neighbours are crossfaded
    idle_rpm: float
    redline_rpm: float
    gear_top_kmh: list[float]  # the automatic gearbox's shift-up speeds (engine sound only)
    upshift_rpm: float  # rpm just after a shift up
    engine_idle_level: float  # engine loudness at idle without throttle (0-1)
    neutral_rev_share: float  # in N, full pedal revs to this share of idle..redline
    pull_rpm: float  # full pedal holds the revs this much higher (fades over the gear)
    gear_end_share: float  # share of the redline reached at the top of a gear
    last_gear_stretch: float  # the last gear runs to its top speed times this
    road_full_kmh: float  # road rumble at full volume from this speed
    wind_full_kmh: float  # wind at full volume from this speed (grows with speed squared)
    screech_brake_from: float  # brake pedal share where tyres start to screech
    screech_min_kmh: float  # no screech below this speed
    screech_side_mps2: float  # cornering force where tyres start to screech
    screech_side_full_mps2: float

    def validate(self) -> None:
        for name in (
            "master_pct",
            "engine_pct",
            "road_pct",
            "tyres_pct",
            "ambience_pct",
            "traffic_pct",
        ):
            require(0 <= getattr(self, name) <= 100, f"{name}: must be 0-100")
        require(0 <= self.traffic_voices <= 12, "traffic_voices: must be 0-12")
        require(self.traffic_hear_m > 0 and self.traffic_refresh_s > 0, "traffic_*: positive")
        layers = self.engine_layers_rpm
        require(len(layers) >= 2 and layers == sorted(layers), "engine_layers_rpm: >= 2, rising")
        require(0 < self.idle_rpm < self.upshift_rpm < self.redline_rpm, "rpm order wrong")
        tops = self.gear_top_kmh
        require(
            len(tops) >= 1
            and tops[0] > 0
            and all(a < b for a, b in zip(tops, tops[1:], strict=False)),
            "gear_top_kmh: at least one speed, positive and strictly rising",
        )
        require(
            all(a < b for a, b in zip(layers, layers[1:], strict=False)),
            "engine_layers_rpm: strictly rising",
        )
        require(0 < self.gear_end_share <= 1, "gear_end_share: must be 0-1")
        require(self.last_gear_stretch > 1, "last_gear_stretch: must be above 1")
        require(0 < self.screech_brake_from < 1, "screech_brake_from: must be 0-1")
        require(self.screech_side_mps2 < self.screech_side_full_mps2, "screech_side_*: order")


@dataclass(frozen=True)
class SessionConfig:
    carla: CarlaConfig
    display: DisplayConfig
    mirrors: MirrorsConfig
    sound: SoundConfig
    controls: ControlsConfig
    ego: EgoConfig
    traffic: TrafficConfig
    game: GameConfig
    session: PhasesConfig
    schedule: ScheduleConfig
    recording: RecordingConfig
    free_events: FreeEventsConfig


@dataclass(frozen=True)
class AppConfig:
    """Everything the program needs, loaded once at start."""

    session: SessionConfig
    events: dict[str, dict[str, Any]]  # raw per-event params, checked by events/registry.py
    map_key: str = ""  # which entry of `maps` built `session`
    maps: dict[str, MapProfile] = field(default_factory=dict)
    session_raw: dict[str, Any] = field(default_factory=dict)  # session.yaml without `maps`

    def with_map(self, key: str) -> AppConfig:
        """The same settings for another map (its profile replaces the map's keys)."""
        if key == self.map_key:
            return self
        if key not in self.maps:
            raise ConfigError(f"map: must be one of {sorted(self.maps)}, got {key!r}")
        session = build_session(self.session_raw, self.maps[key], key)
        return dataclasses.replace(self, session=session, map_key=key)


def build_session(raw: dict[str, Any], profile: MapProfile, key: str) -> SessionConfig:
    """session.yaml's sections with one map profile's keys put in place."""
    merged = {name: dict(section) for name, section in raw.items() if isinstance(section, dict)}
    for name, values in profile.settings.items():
        if name not in merged:
            raise ConfigError(f"maps.{key}.settings: unknown section {name!r}")
        merged[name].update(values)
    try:
        return from_dict(SessionConfig, merged)
    except ConfigError as exc:
        raise ConfigError(f"maps.{key}: {exc}") from None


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
        raw = _read_yaml(session_path)
        maps_raw = raw.pop("maps", None)
        if not isinstance(maps_raw, dict) or not maps_raw:
            raise ConfigError("maps: list at least one map profile")
        maps = {k: from_dict(MapProfile, v, f"maps.{k}") for k, v in maps_raw.items()}
        sessions = {k: build_session(raw, m, k) for k, m in maps.items()}  # checks every map
        key = next(iter(sessions.values())).game.default_map
        if key not in maps:
            raise ConfigError(f"game.default_map: must be one of {sorted(maps)}, got {key!r}")
    except ConfigError as exc:
        raise ConfigError(f"{session_path.name}: {exc}") from None
    session = sessions[key]

    events_raw = _read_yaml(events_path)
    for name, params in events_raw.items():
        if not isinstance(params, dict):
            raise ConfigError(f"{events_path.name}: {name}: expected a mapping of parameters")
    return AppConfig(session=session, events=events_raw, map_key=key, maps=maps, session_raw=raw)


PLAYER_FILE = "player.yaml"
# choices that belong to one map (its start places and recommended traffic)
PER_MAP_CHOICES = ("start_place", "vehicles", "cyclists", "walkers", "standing_people")


@dataclass(frozen=True)
class PlayerSettings:
    """The player's game-menu choices, saved between runs in config/player.yaml (not in
    git). They override the matching values of session.yaml."""

    map: str
    start_place: str
    weather: str
    vehicles: int
    cyclists: int
    walkers: int
    standing_people: int
    brake_strength_pct: int  # full brake at 100 - (this) ... see brake_full_at()
    device: Literal["g923", "keyboard"]
    fullscreen: bool
    show_speed: bool
    accident_events: str  # off | normal | test
    sound_master_pct: int
    sound_engine_pct: int
    sound_road_pct: int
    sound_tyres_pct: int
    sound_ambience_pct: int
    sound_traffic_pct: int
    sound_pack: str

    @classmethod
    def defaults(cls, cfg: AppConfig, map_key: str | None = None) -> PlayerSettings:
        """session.yaml's values for a map (the current one if not given)."""
        cfg = cfg.with_map(map_key or cfg.map_key)
        s = cfg.session
        return cls(
            map=cfg.map_key,
            start_place=s.ego.start_place,
            weather=s.carla.weather,
            vehicles=s.traffic.vehicles,
            cyclists=s.traffic.cyclists,
            walkers=s.traffic.walkers,
            standing_people=s.traffic.standing_people,
            brake_strength_pct=brake_strength_pct(s.controls.brake_full_at),
            device=s.controls.device,
            fullscreen=s.display.fullscreen,
            show_speed=s.display.show_speed,
            accident_events=s.free_events.mode,
            sound_master_pct=s.sound.master_pct,
            sound_engine_pct=s.sound.engine_pct,
            sound_road_pct=s.sound.road_pct,
            sound_tyres_pct=s.sound.tyres_pct,
            sound_ambience_pct=s.sound.ambience_pct,
            sound_traffic_pct=s.sound.traffic_pct,
            sound_pack=s.sound.pack,
        )

    def apply(self, cfg: AppConfig) -> AppConfig:
        """cfg for the chosen map with these choices in place (validated like session.yaml)."""
        cfg = cfg.with_map(self.map)
        s = cfg.session
        session = dataclasses.replace(
            s,
            ego=dataclasses.replace(s.ego, start_place=self.start_place),
            carla=dataclasses.replace(s.carla, weather=self.weather),
            free_events=dataclasses.replace(
                s.free_events, mode=self.accident_events if s.free_events.allowed else "off"
            ),
            display=dataclasses.replace(
                s.display, fullscreen=self.fullscreen, show_speed=self.show_speed
            ),
            sound=dataclasses.replace(
                s.sound,
                master_pct=self.sound_master_pct,
                engine_pct=self.sound_engine_pct,
                road_pct=self.sound_road_pct,
                tyres_pct=self.sound_tyres_pct,
                ambience_pct=self.sound_ambience_pct,
                traffic_pct=self.sound_traffic_pct,
                pack=self.sound_pack,
            ),
            controls=dataclasses.replace(
                s.controls,
                brake_full_at=brake_full_at(self.brake_strength_pct),
                device=self.device,
            ),
            traffic=dataclasses.replace(
                s.traffic,
                vehicles=self.vehicles,
                cyclists=self.cyclists,
                walkers=self.walkers,
                standing_people=self.standing_people,
            ),
        )
        session.ego.validate()
        session.traffic.validate()
        session.controls.validate()
        session.sound.validate()
        return dataclasses.replace(cfg, session=session)


# The menu's "brake strength" 0-100%: 0 = full brake only with the pedal fully down (the
# calibrated emergency press), 100 = full brake at 30% of the travel.
def brake_full_at(strength_pct: int) -> float:
    return round(1.0 - 0.7 * min(100, max(0, strength_pct)) / 100.0, 3)


def brake_strength_pct(full_at: float) -> int:
    return round((1.0 - full_at) / 0.7 * 100.0)


def load_player(cfg: AppConfig, config_dir: Path | None = None) -> PlayerSettings:
    """Saved choices, falling back to session.yaml for anything missing. A file from an
    older version (no `map`) keeps only its map-independent choices; a choice that is no
    longer possible falls back to the defaults (logged), so the game always starts."""
    path = Path(config_dir or DEFAULT_CONFIG_DIR) / PLAYER_FILE
    saved = _read_yaml(path) if path.exists() else {}
    map_key = saved.get("map", cfg.map_key)
    if map_key not in cfg.maps or "map" not in saved:
        map_key = cfg.map_key  # unknown or unnamed map: its start and traffic do not apply
        saved = {k: v for k, v in saved.items() if k not in PER_MAP_CHOICES}
    defaults = PlayerSettings.defaults(cfg, map_key)
    merged = dataclasses.asdict(defaults)
    merged.update({k: v for k, v in saved.items() if k in merged})
    try:
        player = from_dict(PlayerSettings, merged)
        player.apply(cfg)
    except ConfigError as exc:
        log.warning("%s: %s; using the default settings", PLAYER_FILE, exc)
        return defaults
    return player


def save_player(player: PlayerSettings, config_dir: Path | None = None) -> None:
    path = Path(config_dir or DEFAULT_CONFIG_DIR) / PLAYER_FILE
    text = "# Game-menu choices (written by the game; delete to go back to session.yaml)\n"
    path.write_text(text + yaml.safe_dump(dataclasses.asdict(player)), encoding="utf-8")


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
