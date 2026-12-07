"""The systems that make the car drivable. Order in the loop:

InputSystem -> VehicleControlSystem -> WorldStepSystem -> DisplaySystem -> FrameStatsSystem
"""

from __future__ import annotations

import logging
import time

from ..devices.controls import InputDevice
from ..devices.display import Display
from ..sim.connection import CarlaHandles
from ..sim.ego import EgoVehicle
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


class WorldStepSystem(BaseSystem):
    """Advances CARLA by one fixed step and collects that step's camera image."""

    name = "world_step"

    def __init__(self, sim: CarlaHandles, ego: EgoVehicle, state: DriveState) -> None:
        self.sim = sim
        self.ego = ego
        self.state = state

    def tick(self, ctx: LoopContext) -> None:
        frame = self.sim.tick()
        self.state.carla_frame = frame
        self.state.image = self.ego.camera.get(frame)
        self.state.speed_kmh = self.ego.speed_kmh()

    def teardown(self, ctx: LoopContext) -> None:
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
        self.worst_fps = float("inf")

    def setup(self, ctx: LoopContext) -> None:
        self._t0 = time.perf_counter()

    def tick(self, ctx: LoopContext) -> None:
        self._frames += 1
        now = time.perf_counter()
        if now - self._t0 >= self.every_s:
            fps = self._frames / (now - self._t0)
            self.worst_fps = min(self.worst_fps, fps)
            level = logging.WARNING if fps < 0.95 * self.target_fps else logging.INFO
            log.log(level, "frame rate %.1f fps (target %.0f)", fps, self.target_fps)
            self._t0, self._frames = now, 0
