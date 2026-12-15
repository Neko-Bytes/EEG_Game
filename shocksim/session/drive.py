"""The systems that make the car drivable. Order in the loop (session/runner.py):

DisplaySystem -> FrameStatsSystem -> InputSystem -> WorldWaitSystem
-> VehicleControlSystem -> (events) -> WorldStepSystem

The display shows the picture collected in the frame before, straight after the
pacer's wait, so pictures appear at an even rhythm.
"""

from __future__ import annotations

import logging
import math
import time

from ..core.gears import GearBox, drive_command
from ..core.sound_mix import CarSound, mix
from ..devices.audio import Audio
from ..devices.controls import InputDevice
from ..devices.display import Display
from ..sim.ego import EgoVehicle
from ..sim.stepper import PipelinedStepper
from ..sim.traffic import TrafficKeeper, driver_view
from ..sim.traffic_rules import JunctionClearer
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
        elif self.device.pause_requested:
            self.device.pause_requested = False
            ctx.request_pause()

    def teardown(self, ctx: LoopContext) -> None:
        self.device.close()


class VehicleControlSystem(BaseSystem):
    """Driver input -> the car, through the R/N/D gearbox (paddles only below
    max_shift_speed_kmh; a refused shift shows a hint for hint_s)."""

    name = "vehicle_control"

    def __init__(self, ego: EgoVehicle, state: DriveState, gears: GearBox, hint_s: float) -> None:
        self.ego = ego
        self.state = state
        self.gears = gears
        self.hint_s = hint_s
        state.gear = gears.gear

    def tick(self, ctx: LoopContext) -> None:
        s = self.state
        c = s.control
        if c.shift:
            before, refused = self.gears.gear, self.gears.refused
            if self.gears.shift(c.shift, s.speed_kmh):
                log.info("gear %s -> %s", before, self.gears.gear)
            elif self.gears.refused > refused:  # too fast (not: already in D or R)
                s.hint = "Slow down to change gear"
                s.hint_until_s = ctx.clock.sim_time_s + self.hint_s
        s.gear = self.gears.gear
        cmd = drive_command(s.gear, c.throttle, c.brake)
        self.ego.apply_control(c.steer, cmd.throttle, cmd.brake, cmd.reverse)

    def teardown(self, ctx: LoopContext) -> None:
        try:
            self.ego.apply_control(0.0, 0.0, 1.0)
        except Exception:
            pass


class TrafficKeeperSystem(BaseSystem):
    """Every recycle_every_s: moves stuck cars away and, on big maps, traffic left far
    behind to spots near the driver; in between it collects pedestrian navmesh points
    (big maps only). See sim/traffic.py:TrafficKeeper. Runs between world wait and step."""

    name = "traffic_keeper"

    def __init__(
        self, keeper: TrafficKeeper, ego: EgoVehicle, every_s: float, sample_every_s: float
    ) -> None:
        self.keeper = keeper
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
            if self.keeper.bubble:
                self.ego.bring_spectator()  # keep streaming centred on the driver
            eye = self.ego.camera.sensor.get_location()
            self.keeper.step(view, eye, now, self.every_s)
        elif self.keeper.bubble and now >= self._next_sample_s:  # never both in one frame
            self._next_sample_s = now + self.sample_every_s
            self.keeper.sample_navigation(view)

    def teardown(self, ctx: LoopContext) -> None:
        log.info("traffic keeper: %s", self.keeper.summary())


class JunctionSystem(BaseSystem):
    """Do not block the box: a few times a second, cars about to enter a junction whose exit
    lane is full wait before it (sim/traffic_rules.py). Runs between world wait and step."""

    name = "junction_rules"

    def __init__(self, clearer: JunctionClearer, car_ids: list[int], every_s: float) -> None:
        self.clearer = clearer
        self.car_ids = car_ids
        self.every_s = every_s
        self._next_s = 0.0

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        if now < self._next_s:
            return
        self._next_s = now + self.every_s
        self.clearer.step(self.car_ids, now)

    def teardown(self, ctx: LoopContext) -> None:
        log.info("junction rules: %d cars held before a full junction exit", self.clearer.holds)


class SoundSystem(BaseSystem):
    """Engine, road, wind, tyres and ambience follow the car (core/sound_mix.py)."""

    name = "sound"

    def __init__(self, audio: Audio, state: DriveState) -> None:
        self.audio = audio
        self.state = state

    def setup(self, ctx: LoopContext) -> None:
        self.audio.open()

    def tick(self, ctx: LoopContext) -> None:
        s = self.state
        side = s.speed_kmh / 3.6 * math.radians(s.yaw_rate_dps)
        car = CarSound(s.speed_kmh, s.control.throttle, s.control.brake, s.gear, side)
        self.audio.set(*mix(car, self.audio.cfg))

    def teardown(self, ctx: LoopContext) -> None:
        self.audio.close()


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
            self.state.yaw_rate_dps = self.ego.yaw_rate_dps()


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
            self.state.mirrors = {n: m.latest() for n, m in self.ego.mirrors.items()}

    def teardown(self, ctx: LoopContext) -> None:
        self.stepper.close()
        self.ego.camera.stop()
        for mirror in self.ego.mirrors.values():
            mirror.stop()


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
        hint = s.hint if ctx.clock.sim_time_s < s.hint_until_s else ""
        self.display.draw(s.image, s.speed_kmh, s.photodiode_on, s.gear, hint, s.mirrors)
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
        now = time.perf_counter()
        if ctx.resumed:  # the pause is not a slow frame
            self._last, self._t0, self._frames = 0.0, now, 0
        self._frames += 1
        if self._last:
            self.frame_times_s.append(now - self._last)
        self._last = now
        if now - self._t0 >= self.every_s:
            fps = self._frames / (now - self._t0)
            self.worst_fps = min(self.worst_fps, fps)
            level = logging.WARNING if fps < 0.95 * self.target_fps else logging.INFO
            log.log(level, "frame rate %.1f fps (target %.0f)", fps, self.target_fps)
            self._t0, self._frames = now, 0
