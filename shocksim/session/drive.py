"""The systems that make the car drivable. Order in the loop (session/runner.py):

DisplaySystem -> FrameStatsSystem -> InputSystem -> WorldWaitSystem
-> VehicleControlSystem -> (events) -> WorldStepSystem

The display shows the picture collected in the frame before, straight after the
pacer's wait, so pictures appear at an even rhythm.
"""

from __future__ import annotations

import logging
import time

from ..devices.controls import InputDevice
from ..devices.display import Display
from ..sim.ego import EgoVehicle
from ..sim.signals import SignalManager
from ..sim.stepper import PipelinedStepper
from ..sim.traffic import TrafficBubble, driver_view
from .state import DriveState, PhotodiodeSink
from .systems import BaseSystem, LoopContext

log = logging.getLogger(__name__)


class InputSystem(BaseSystem):
    name = "input"

    def __init__(self, device: InputDevice, state: DriveState) -> None:
        self.device = device
        self.state = state

    def setup(self, ctx: LoopContext) -> None:
        self.device.open()

    def tick(self, ctx: LoopContext) -> None:
        self.state.control = self.device.poll(ctx.dt_s)
        if self.device.quit_requested:
            ctx.request_stop("quit by operator")

    def teardown(self, ctx: LoopContext) -> None:
        self.device.close()


class VehicleControlSystem(BaseSystem):
    name = "vehicle_control"

    def __init__(self, ego: EgoVehicle, state: DriveState) -> None:
        self.ego = ego
        self.state = state

    def tick(self, ctx: LoopContext) -> None:
        c = self.state.control
        self.ego.apply_control(c.steer, c.throttle, c.brake)

    def teardown(self, ctx: LoopContext) -> None:
        try:
            self.ego.apply_control(0.0, 0.0, 1.0)
        except Exception:
            pass


class TrafficBubbleSystem(BaseSystem):
    """Big maps: collects pedestrian navmesh points and, every recycle_every_s, moves
    traffic left far behind to spots near the driver (sim/traffic.py:TrafficBubble).
    Runs between world wait and world step."""

    name = "traffic_bubble"

    def __init__(
        self, bubble: TrafficBubble, ego: EgoVehicle, every_s: float, sample_every_s: float
    ) -> None:
        self.bubble = bubble
        self.ego = ego
        self.every_s = every_s
        self.sample_every_s = sample_every_s
        self._next_step_s = every_s
        self._next_sample_s = 0.0

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        if now < self._next_sample_s and now < self._next_step_s:
            return
        view = driver_view(self.ego.vehicle)
        if now >= self._next_step_s:
            self._next_step_s = now + self.every_s
            self.ego.bring_spectator()  # keep streaming centred on the driver
            self.bubble.step(view)
        elif now >= self._next_sample_s:  # never both in one frame: each costs CARLA time
            self._next_sample_s = now + self.sample_every_s
            self.bubble.sample_navigation(view)

    def teardown(self, ctx: LoopContext) -> None:
        b = self.bubble
        log.info(
            "traffic bubble moved %d near the driver (%s); most moves of one actor: %d; "
            "moved people walking afterwards: %d, not walking: %d",
            b.moved,
            ", ".join(f"{k} {n}" for k, n in b.moved_by_kind.items()),
            max(b.moves_per_actor.values(), default=0),
            b.people_walking,
            b.people_stuck,
        )


class SignalSystem(BaseSystem):
    """Makes the lights ahead of the driver mostly green (sim/signals.py). Runs between
    world wait and world step, a few times per second."""

    name = "signals"

    def __init__(self, manager: SignalManager, ego: EgoVehicle, state: DriveState, every_s: float):
        self.manager = manager
        self.ego = ego
        self.state = state
        self.every_s = every_s
        self._next_s = 0.0

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        if now < self._next_s:
            return
        self._next_s = now + self.every_s
        self.manager.step(driver_view(self.ego.vehicle), self.state.speed_kmh / 3.6, now)

    def teardown(self, ctx: LoopContext) -> None:
        m = self.manager
        log.info("signals: driver met %d green and %d red lights", m.green_met, m.red_met)
        try:
            m.release_all()
        except Exception:
            pass  # the server may already be gone


class WorldWaitSystem(BaseSystem):
    """First half of the pipelined world step: wait until CARLA has finished the step
    started last frame, so controls and events below act on a settled world."""

    name = "world_wait"

    def __init__(self, stepper: PipelinedStepper, ego: EgoVehicle, state: DriveState) -> None:
        self.stepper = stepper
        self.ego = ego
        self.state = state

    def tick(self, ctx: LoopContext) -> None:
        frame = self.stepper.wait()
        if frame is not None:
            self.state.carla_frame = frame
            self.state.speed_kmh = self.ego.speed_kmh()


class WorldStepSystem(BaseSystem):
    """Second half: start the next CARLA step in the background, then collect the
    picture of the step that just finished. CARLA renders that picture while it
    already simulates the next step, which keeps 30 fps with full traffic
    (measured: 45 ms per frame one after the other, 26 ms pipelined).

    The cost is one frame (33 ms) between an input or event and the screen;
    sim/stepper.py:PIPELINE_DELAY_FRAMES tells the photodiode square to wait for it.
    """

    name = "world_step"

    def __init__(self, stepper: PipelinedStepper, ego: EgoVehicle, state: DriveState) -> None:
        self.stepper = stepper
        self.ego = ego
        self.state = state

    def tick(self, ctx: LoopContext) -> None:
        finished = self.stepper.last_frame
        self.stepper.start()
        if finished is not None:
            self.state.image = self.ego.camera.get(finished)

    def teardown(self, ctx: LoopContext) -> None:
        self.stepper.close()
        self.ego.camera.stop()


class DisplaySystem(BaseSystem):
    name = "display"

    def __init__(self, display: Display, state: DriveState, photodiode: PhotodiodeSink) -> None:
        self.display = display
        self.state = state
        self.photodiode = photodiode

    def setup(self, ctx: LoopContext) -> None:
        self.display.open()

    def tick(self, ctx: LoopContext) -> None:
        s = self.state
        self.display.draw(s.image, s.speed_kmh, s.photodiode_on)
        self.photodiode.frame_shown()

    def teardown(self, ctx: LoopContext) -> None:
        self.display.close()


class FrameStatsSystem(BaseSystem):
    """Logs the real frame rate every few seconds, so drops show up in the log."""

    name = "frame_stats"

    def __init__(self, every_s: float = 10.0, target_fps: float = 60.0) -> None:
        self.every_s = every_s
        self.target_fps = target_fps
        self._t0 = 0.0
        self._frames = 0
        self._last = 0.0
        self.worst_fps = float("inf")
        self.frame_times_s: list[float] = []  # time between frames, for the end-of-run summary

    def setup(self, ctx: LoopContext) -> None:
        self._t0 = time.perf_counter()

    def tick(self, ctx: LoopContext) -> None:
        self._frames += 1
        now = time.perf_counter()
        if self._last:
            self.frame_times_s.append(now - self._last)
        self._last = now
        if now - self._t0 >= self.every_s:
            fps = self._frames / (now - self._t0)
            self.worst_fps = min(self.worst_fps, fps)
            level = logging.WARNING if fps < 0.95 * self.target_fps else logging.INFO
            log.log(level, "frame rate %.1f fps (target %.0f)", fps, self.target_fps)
            self._t0, self._frames = now, 0
