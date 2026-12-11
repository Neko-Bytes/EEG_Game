"""The one main loop. It owns time; nothing else advances the clock.

Each frame runs every system's tick() in the listed order, then advances the
clock by one fixed step. Typical order (wired in session/runner.py):

    display -> stats -> input -> world wait -> control -> events -> world step

Events run before the world step, so an event's action lands in the CARLA step
started that frame. Its picture is shown two loop frames later (pipelined step,
then display at the start of the next frame); the photodiode square skips the one
draw in between, so it lights up in the same picture as the event.

CARLA calls from systems are safe only between world wait and world step: after
world step starts the next CARLA step in a background thread, nothing may call
CARLA until the next frame's world wait.

Teardown always runs, in reverse order, even after an error or Ctrl+C, and a
failing teardown does not stop the others.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence

from ..core import markers
from ..core.frame_profile import FrameProfile
from .systems import LoopContext, System

log = logging.getLogger(__name__)


class FramePacer:
    """Sleeps so frames are shown at real-time speed (CARLA sync mode does not wait)."""

    def __init__(self, dt_s: float, clock: Callable[[], float] = time.perf_counter) -> None:
        self.dt_s = dt_s
        self._clock = clock
        self._next: float | None = None
        self.late_frames = 0

    def reset(self) -> None:
        """Start a fresh rhythm (after a pause), without counting a late frame."""
        self._next = None

    def wait(self) -> None:
        now = self._clock()
        if self._next is None:
            self._next = now + self.dt_s
            return
        remaining = self._next - now
        if remaining > 0:
            time.sleep(remaining)
            self._next += self.dt_s
        else:
            self.late_frames += 1
            # fell behind: resync instead of rushing to catch up
            self._next = now + self.dt_s


class MainLoop:
    def __init__(
        self,
        systems: Sequence[System],
        ctx: LoopContext,
        pacer: FramePacer | None = None,
        profile: FrameProfile | None = None,
        clock: Callable[[], float] = time.perf_counter,
        on_pause: Callable[[], str] | None = None,
    ) -> None:
        """on_pause: shows the pause menu and returns "resume" or why to stop (e.g. "menu",
        "quit"). Without it, a pause request ends the run (Esc = stop)."""
        names = [s.name for s in systems]
        if len(set(names)) != len(names):
            raise ValueError(f"system names must be unique: {names}")
        self.systems = list(systems)
        self.ctx = ctx
        self.pacer = pacer
        self.profile = profile
        self._clock = clock
        self.on_pause = on_pause

    def run(self, max_frames: int | None = None, duration_s: float | None = None) -> str:
        """Run until a system requests a stop, or a frame/time limit is hit.

        Returns the stop reason.
        """
        ctx = self.ctx
        started: list[System] = []
        try:
            for system in self.systems:
                system.setup(ctx)
                started.append(system)

            start_frame = ctx.clock.frame
            start_time = ctx.clock.sim_time_s
            while not ctx.stopping:
                self._tick_all(ctx)
                ctx.resumed = False
                ctx.clock.advance(ctx.dt_s)
                if ctx.pause_requested:
                    self._pause(ctx)
                if max_frames is not None and ctx.clock.frame - start_frame >= max_frames:
                    ctx.request_stop("max_frames")
                elapsed_s = ctx.clock.sim_time_s - start_time
                if duration_s is not None and elapsed_s >= duration_s - 1e-9:
                    ctx.request_stop("duration")
                if self.pacer is not None and not ctx.stopping:
                    self.pacer.wait()
        except KeyboardInterrupt:
            ctx.request_stop("keyboard_interrupt")
            raise
        except Exception as exc:
            ctx.request_stop(f"error: {exc}")
            raise
        finally:
            for system in reversed(started):
                try:
                    system.teardown(ctx)
                except Exception:
                    log.exception("teardown of %s failed", system.name)
        return ctx.stop_reason or "stopped"

    def _pause(self, ctx: LoopContext) -> None:
        """Between frames: no system ticks, so CARLA (sync mode) and the clock stand still."""
        ctx.pause_requested = False
        if self.on_pause is None:
            ctx.request_stop("quit by operator")
            return
        ctx.emit(markers.PAUSE_START)
        choice = self.on_pause()
        ctx.emit(markers.PAUSE_END, choice=choice)
        if choice != "resume":
            ctx.request_stop(choice)
            return
        ctx.resumed = True
        if self.pacer is not None:
            self.pacer.reset()

    def _tick_all(self, ctx: LoopContext) -> None:
        if self.profile is None:
            for system in self.systems:
                system.tick(ctx)
            return
        times_s: dict[str, float] = {}
        for system in self.systems:
            t0 = self._clock()
            try:
                system.tick(ctx)
            finally:
                times_s[system.name] = self._clock() - t0
        warning = self.profile.add_frame(times_s)
        if warning:
            log.warning("%s", warning)
