"""Builds every part from the settings and runs it. The only place that wires layers together."""

from __future__ import annotations

import logging
from dataclasses import replace

from ..config import AppConfig
from ..core import markers
from ..core.clock import SimClock
from ..core.context import LoopContext
from ..core.frame_profile import FrameProfile
from ..core.frame_stats import summarize
from ..core.sinks import ConsoleSink, MultiSink
from ..devices.controls import make_input_device
from ..devices.display import Display
from ..sim.connection import carla_session
from ..sim.ego import EgoVehicle
from ..sim.signals import SignalManager
from ..sim.stepper import PIPELINE_DELAY_FRAMES, PipelinedStepper
from ..sim.traffic import CityTraffic, TrafficBubble, road_spawn_points
from .drive import (
    DisplaySystem,
    FrameStatsSystem,
    InputSystem,
    SignalSystem,
    TrafficBubbleSystem,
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
) -> str:
    """Drive the map with traffic (M2) and no events. Esc to stop.

    autopilot: the car drives itself (for unattended performance tests); the wheel and
    pedals are not read.
    """
    s = cfg.session
    state = DriveState()
    # An event in loop frame k is simulated in CARLA step k, whose picture is collected
    # in frame k + 1 and drawn at the start of frame k + 2. The first draw after the
    # event (frame k + 1) still shows the older picture, so the square skips that one.
    photodiode = PhotodiodeSink(state, delay_frames=PIPELINE_DELAY_FRAMES)
    sinks = MultiSink([ConsoleSink(), photodiode])
    ctx = LoopContext(clock=SimClock(), markers=sinks, dt_s=s.carla.fixed_delta_s)
    stats = FrameStatsSystem(target_fps=s.carla.target_fps)

    with carla_session(s.carla) as sim:
        ego = EgoVehicle.spawn(sim.world, sim.actors, s.ego, s.display)
        ego.bring_spectator()
        for _ in range(s.carla.streaming_settle_frames):  # let the area around the car load
            sim.tick()
        bubble: list[BaseSystem] = []
        if traffic:
            road_spots = road_spawn_points(sim.world.get_map())
            hidden_deg = s.display.fov_deg / 2 + s.traffic.view_margin_deg
            city = CityTraffic.spawn(sim, s.traffic, ego.vehicle, road_spots, hidden_deg)
            if s.traffic.recycle_far_m > 0:
                keeper = TrafficBubble(sim, city, s.traffic, road_spots, hidden_deg)
                bubble = [
                    TrafficBubbleSystem(
                        keeper, ego, s.traffic.recycle_every_s, s.traffic.nav_sample_every_s
                    )
                ]
        lights: list[BaseSystem] = []
        if s.signals.enabled:
            lights = [
                SignalSystem(
                    SignalManager(sim.world, s.signals), ego, state, s.signals.step_every_s
                )
            ]
        stepper = PipelinedStepper(sim.tick)
        if autopilot:
            ego.set_autopilot(sim.traffic_manager)
            log.info("autopilot: the car drives itself; wheel and pedals are ignored")
        # Display first: right after the pacer's wait, so pictures appear at an even
        # rhythm (drawing at the end of the frame made them uneven: 78% of frames
        # within 1/29 s, measured 2026-12-07). Controls go between wait and step.
        # Autopilot still reads the keyboard so Esc works and the window stays responsive;
        # only the controls are not sent to the car.
        controls = replace(s.controls, device="keyboard") if autopilot else s.controls
        control: list[BaseSystem] = [] if autopilot else [VehicleControlSystem(ego, state)]
        systems: list[BaseSystem] = [
            DisplaySystem(Display(s.display, "shocksim - free drive"), state, photodiode),
            stats,
            InputSystem(make_input_device(controls), state),
            WorldWaitSystem(stepper, ego, state),
            *bubble,
            *lights,
            *control,
            WorldStepSystem(stepper, ego, state),
        ]
        pacer = FramePacer(s.carla.fixed_delta_s)
        profile = FrameProfile(1.0 / s.carla.smooth_threshold_fps, s.carla.stall_warn_s)
        ctx.emit(markers.FREE_DRIVE_START)
        try:
            reason = MainLoop(systems, ctx, pacer, profile).run(duration_s=duration_s)
        finally:
            # In finally, so Ctrl+C and crashes still leave the timing numbers in the log.
            ctx.emit(markers.FREE_DRIVE_END, reason=ctx.stop_reason or "unknown")
            sinks.close()
            _log_summary(ctx, pacer, stats, s.carla.smooth_threshold_fps)
            log.info("loop profile: %s", profile.line())
    return reason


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
