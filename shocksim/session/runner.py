"""Builds every part from the settings and runs it. The only place that wires layers together."""

from __future__ import annotations

import logging

from ..config import AppConfig
from ..core import markers
from ..core.clock import SimClock
from ..core.context import LoopContext
from ..core.sinks import ConsoleSink, MultiSink
from ..devices.controls import make_input_device
from ..devices.display import Display
from ..sim.connection import carla_session
from ..sim.ego import EgoVehicle
from .drive import (
    DisplaySystem,
    FrameStatsSystem,
    InputSystem,
    VehicleControlSystem,
    WorldStepSystem,
)
from .loop import FramePacer, MainLoop
from .state import DriveState, PhotodiodeSink

log = logging.getLogger(__name__)


def run_free_drive(cfg: AppConfig, duration_s: float | None = None) -> str:
    """Milestone M1: drive the map with no traffic and no events. Esc to stop."""
    s = cfg.session
    state = DriveState()
    photodiode = PhotodiodeSink(state)
    sinks = MultiSink([ConsoleSink(), photodiode])
    ctx = LoopContext(clock=SimClock(), markers=sinks, dt_s=s.carla.fixed_delta_s)
    stats = FrameStatsSystem(target_fps=s.carla.target_fps)

    with carla_session(s.carla) as sim:
        ego = EgoVehicle.spawn(sim.world, sim.actors, s.ego, s.display)
        systems = [
            InputSystem(make_input_device(s.controls), state),
            VehicleControlSystem(ego, state),
            WorldStepSystem(sim, ego, state),
            DisplaySystem(Display(s.display, "shocksim - free drive"), state, photodiode),
            stats,
        ]
        pacer = FramePacer(s.carla.fixed_delta_s)
        ctx.emit(markers.FREE_DRIVE_START)
        try:
            reason = MainLoop(systems, ctx, pacer).run(duration_s=duration_s)
        finally:
            ctx.emit(markers.FREE_DRIVE_END, reason=ctx.stop_reason or "unknown")
            sinks.close()
    log.info(
        "free drive ended (%s) after %.0f s; late frames: %d; worst fps: %s",
        reason,
        ctx.clock.sim_time_s,
        pacer.late_frames,
        "n/a" if stats.worst_fps == float("inf") else f"{stats.worst_fps:.1f}",
    )
    return reason
