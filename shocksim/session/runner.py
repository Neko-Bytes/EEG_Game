"""Builds every part from the settings and runs it. The only place that wires layers together."""

from __future__ import annotations

import logging
import random
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

from ..config import AppConfig, load_player, save_player
from ..core import markers
from ..core.clock import SimClock
from ..core.context import LoopContext
from ..core.frame_profile import FrameProfile
from ..core.frame_stats import summarize
from ..core.free_plan import FreePlan
from ..core.gears import GearBox
from ..core.launcher_model import LauncherModel
from ..core.sinks import ConsoleSink, MultiSink
from ..devices.audio import Audio
from ..devices.controls import make_input_device
from ..devices.display import Display
from ..devices.launcher import START, Launcher
from ..devices.menu import QUIT, RESTART, TO_MENU, GameMenu
from ..events import hazards as _hazards  # noqa: F401  (registers the events)
from ..events import registry
from ..events.common import Env
from ..recording.lsl_status import LslMonitor
from ..recording.session_recording import open_recording
from ..sim.car_hearing import NearbyCars
from ..sim.connection import CarlaHandles, carla_session
from ..sim.ego import EgoVehicle
from ..sim.incidents import IncidentSensors
from ..sim.stepper import PIPELINE_DELAY_FRAMES, PipelinedStepper
from ..sim.traffic import CityTraffic, TrafficKeeper, road_spawn_points
from ..sim.traffic_rules import JunctionClearer, StopAudit
from .drive import (
    DisplaySystem,
    EventSystem,
    FrameStatsSystem,
    IncidentSystem,
    InputSystem,
    JunctionSystem,
    SoundSystem,
    TelemetrySystem,
    TrafficKeeperSystem,
    VehicleControlSystem,
    WorldStepSystem,
    WorldWaitSystem,
)
from .loop import FramePacer, MainLoop
from .state import DriveState, PhotodiodeSink
from .systems import BaseSystem

log = logging.getLogger(__name__)


def run_free_drive(
    cfg: AppConfig,
    duration_s: float | None = None,
    traffic: bool = True,
    autopilot: bool = False,
    menu: GameMenu | None = None,
    events_with_autopilot: bool = False,
) -> str:
    """Drive the map with traffic (M2) and no events. Returns why it ended.

    autopilot: the car drives itself (for unattended performance tests); the wheel and
    pedals are not read.
    menu: the game window's menu. With it, loading shows a loading screen and Esc pauses
    (Resume / Quit to menu / Quit game); without it, Esc ends the drive.
    """
    s = cfg.session
    state = DriveState()
    # An event in loop frame k is simulated in CARLA step k, whose picture is collected
    # in frame k + 1 and drawn at the start of frame k + 2. The first draw after the
    # event (frame k + 1) still shows the older picture, so the square skips that one.
    photodiode = PhotodiodeSink(state, delay_frames=PIPELINE_DELAY_FRAMES)
    rec = open_recording(
        s.recording,
        "autopilot_test" if autopilot else "free_drive",
        1.0 / s.carla.fixed_delta_s,
        meta={"map": cfg.map_key, "weather": s.carla.weather, "traffic": s.traffic.vehicles},
    )
    sinks = MultiSink([ConsoleSink(), photodiode, *rec.marker_sinks])
    ctx = LoopContext(
        clock=SimClock(),
        markers=sinks,
        dt_s=s.carla.fixed_delta_s,
        stamp=rec.stamp,
        aftermath_s=s.recording.event_aftermath_s,
    )
    stats = FrameStatsSystem(target_fps=s.carla.target_fps)

    hearing: list[NearbyCars] = []  # the cars to hear (filled when traffic is spawned)
    with ExitStack() as cleanup:  # leaves CARLA clean however the drive ends

        def prepare() -> tuple[CarlaHandles, EgoVehicle, list[BaseSystem]]:
            sim = cleanup.enter_context(carla_session(s.carla))
            ego = EgoVehicle.spawn(
                sim.world, sim.actors, s.ego, s.display, s.mirrors, s.carla.fixed_delta_s
            )
            for _ in range(s.carla.streaming_settle_frames):  # let the area around the car load
                sim.tick()
            keep: list[BaseSystem] = []
            if traffic:
                town = sim.world.get_map()
                road_spots = road_spawn_points(town)
                hidden_deg = s.display.fov_deg / 2 + s.traffic.view_margin_deg
                city = CityTraffic.spawn(sim, s.traffic, ego.vehicle, town, road_spots)
                mirror_deg = s.mirrors.rear_half_angle_deg() + s.traffic.mirror_margin_deg
                if not s.mirrors.enabled:
                    mirror_deg = 0.0
                keeper = TrafficKeeper(
                    sim, city, s.traffic, town, road_spots, hidden_deg, mirror_deg
                )
                t = s.traffic
                keep = [TrafficKeeperSystem(keeper, ego, t.recycle_every_s, t.nav_sample_every_s)]
                hearing.append(
                    NearbyCars(
                        sim.world, ego.vehicle, lambda: list(city.vehicles), s.sound.traffic_hear_m
                    )
                )
                clearer = JunctionClearer(sim.world, town, sim.traffic_manager, t, city.driver)
                audit = StopAudit(sim.world, town, t)
                keep.append(
                    JunctionSystem(
                        clearer, audit, city.vehicles, city.walkers, ego.vehicle.id, t.box_every_s
                    )
                )
            return sim, ego, keep

        if menu is None:
            sim, ego, keep = prepare()
        else:
            wait = "Starting the city with your settings (about a minute the first time)"
            sim, ego, keep = menu.while_loading(prepare, wait)
            if menu.quit_requested:
                return QUIT
        stepper = PipelinedStepper(sim.tick)
        event_ids = {n: i + 1 for i, n in enumerate(sorted(registry.available()))}
        if autopilot:
            ego.set_autopilot(sim.traffic_manager)
            log.info("autopilot: the car drives itself; wheel and pedals are ignored")
        # Display first: right after the pacer's wait, so pictures appear at an even
        # rhythm (drawing at the end of the frame made them uneven: 78% of frames
        # within 1/29 s, measured 2026-12-07). Controls go between wait and step.
        # Autopilot still reads the keyboard so Esc works and the window stays responsive;
        # only the controls are not sent to the car.
        controls = replace(s.controls, device="keyboard") if autopilot else s.controls
        gears = GearBox(s.ego.start_gear, s.ego.max_shift_speed_kmh)
        control: list[BaseSystem] = (
            [] if autopilot else [VehicleControlSystem(ego, state, gears, s.display.hint_s)]
        )
        incident: list[BaseSystem] = (
            [
                IncidentSystem(
                    IncidentSensors.spawn(
                        sim.world, sim.actors, ego.vehicle, s.recording.lane_sensor
                    ),
                    sim.world,
                    sim.world.get_map(),
                    ego,
                    state,
                    s.recording,
                )
            ]
            if s.recording.incidents
            else []
        )
        plan = FreePlan(s.free_events)
        event_systems: list[BaseSystem] = (
            [
                EventSystem(
                    plan,
                    Env(
                        sim.world,
                        sim.world.get_map(),
                        ego.vehicle,
                        sim.actors,
                        random.Random(s.free_events.seed),
                    ),
                    cfg.events,
                    state,
                    s.free_events,
                )
            ]
            if plan.enabled and (not autopilot or events_with_autopilot)
            else []
        )
        systems: list[BaseSystem] = [
            DisplaySystem(
                Display(s.display, "shocksim - free drive", s.mirrors), state, photodiode
            ),
            stats,
            InputSystem(make_input_device(controls), state),
            WorldWaitSystem(stepper, ego, state),
            *keep,
            TelemetrySystem(
                sim.world, ego, state, rec.telemetry, s.recording.telemetry_every_frames, event_ids
            ),
            *incident,
            *control,
            *event_systems,
            SoundSystem(Audio(s.sound), state, hearing[0] if hearing else None),
            WorldStepSystem(stepper, ego, state),
        ]
        pacer = FramePacer(s.carla.fixed_delta_s)
        profile = FrameProfile(1.0 / s.carla.smooth_threshold_fps, s.carla.stall_warn_s)
        on_pause = menu.pause if menu is not None else None
        ctx.emit(markers.FREE_DRIVE_START)
        try:
            reason = MainLoop(systems, ctx, pacer, profile, on_pause=on_pause).run(
                duration_s=duration_s
            )
        finally:
            # In finally, so Ctrl+C and crashes still leave the timing numbers in the log.
            ctx.emit(markers.FREE_DRIVE_END, reason=ctx.stop_reason or "unknown")
            sinks.close()
            _log_summary(ctx, pacer, stats, s.carla.smooth_threshold_fps)
            log.info("loop profile: %s", profile.line())
    return reason


def run_game(cfg: AppConfig, config_dir: Path | None = None, windowed: bool = False) -> None:
    """The game: the launcher window (every setting, Start / Quit), then a drive without a
    time limit; Esc pauses it (Resume / Back to launcher / Quit). Settings are saved in
    config/player.yaml. windowed: always drive in a window (for testing)."""
    player = load_player(cfg, config_dir)
    monitor = LslMonitor(
        cfg.session.recording, 1.0 / cfg.session.carla.fixed_delta_s
    )  # streams live from game start, so the recording PC can connect before the drive
    monitor.start()
    launcher = Launcher(LauncherModel(cfg), monitor.status)
    while True:
        choice, changed = launcher.run(player)
        if changed != player:
            save_player(changed, config_dir)
            player = changed
        if choice != START:
            return
        log.info("play: %s", player)
        drive_cfg = player.apply(cfg)
        if windowed:
            s = drive_cfg.session
            display = replace(s.display, fullscreen=False)
            drive_cfg = replace(drive_cfg, session=replace(s, display=display))
        menu = GameMenu(drive_cfg.session.display, status=monitor.status)
        menu.open()
        try:
            reason = RESTART
            while reason == RESTART:  # Esc > Restart: same settings, fresh drive
                reason = run_free_drive(drive_cfg, menu=menu)
        finally:
            menu.close()
        if reason != TO_MENU:
            return  # Quit, or the window was closed


def _log_summary(
    ctx: LoopContext, pacer: FramePacer, stats: FrameStatsSystem, smooth_fps: float
) -> None:
    worst = "n/a" if stats.worst_fps == float("inf") else f"{stats.worst_fps:.1f}"
    log.info(
        "free drive ended (%s) after %.0f s; late frames: %d; worst fps: %s",
        ctx.stop_reason or "unknown",
        ctx.clock.sim_time_s,
        pacer.late_frames,
        worst,
    )
    log.info("frame timing: %s", summarize(stats.frame_times_s, smooth_fps).line())
