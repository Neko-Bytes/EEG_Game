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
from typing import Any

from ..config import FreeEventsConfig, RecordingConfig
from ..core import markers
from ..core.free_plan import FreePlan
from ..core.gears import GearBox, drive_command
from ..core.incidents import Cooldown, HardBrakeDetector, RedLightWatcher, cause, collision_marker
from ..core.sound_mix import CarSound, mix
from ..core.telemetry import Telemetry
from ..core.traffic_mix import voices
from ..devices.audio import Audio
from ..devices.controls import InputDevice
from ..devices.display import Display
from ..events import registry
from ..events.base import EventState, ShockEvent
from ..events.common import Env, road_is_clear
from ..sim.car_hearing import NearbyCars
from ..sim.ego import EgoVehicle
from ..sim.incidents import IncidentSensors
from ..sim.stepper import PipelinedStepper
from ..sim.traffic import TrafficKeeper, driver_view
from ..sim.traffic_rules import JunctionClearer, StopAudit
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

    def __init__(
        self,
        clearer: JunctionClearer,
        audit: StopAudit,
        car_ids: list[int],
        walker_ids: list[int],
        driver_id: int,
        every_s: float,
    ) -> None:
        self.clearer = clearer
        self.audit = audit
        self.car_ids = car_ids
        self.walker_ids = walker_ids
        self.driver_id = driver_id
        self.every_s = every_s
        self._next_s = 0.0

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        if now < self._next_s:
            return
        self._next_s = now + self.every_s
        self.clearer.step(self.car_ids, now)
        self.audit.step(self.car_ids, self.walker_ids, self.driver_id, now, self.clearer.held_ids())

    def teardown(self, ctx: LoopContext) -> None:
        log.info("junction rules: %d cars held before a full junction exit", self.clearer.holds)
        log.info("traffic audit, stops from speed by reason: %s", self.audit.counts or "none")


class TelemetrySystem(BaseSystem):
    """The car's state every telemetry_every_frames frames, to every output (LSL stream and
    CSV file) with the same LSL timestamp. Also keeps the accelerations in DriveState.
    Reads the world snapshot, so it costs no server calls."""

    name = "telemetry"

    def __init__(
        self,
        world: Any,
        ego: EgoVehicle,
        state: DriveState,
        outputs: list[Any],
        every_frames: int,
        event_ids: dict[str, int],
    ) -> None:
        self.world = world
        self.ego = ego
        self.state = state
        self.outputs = outputs
        self.every_frames = every_frames
        self.event_ids = event_ids

    def tick(self, ctx: LoopContext) -> None:
        snap = self.world.get_snapshot().find(self.ego.vehicle.id)
        if snap is None:
            return
        tf, acc = snap.get_transform(), snap.get_acceleration()
        yaw = math.radians(tf.rotation.yaw)
        s = self.state
        s.accel_long_mps2 = acc.x * math.cos(yaw) + acc.y * math.sin(yaw)
        s.accel_lat_mps2 = -acc.x * math.sin(yaw) + acc.y * math.cos(yaw)
        if not self.outputs or ctx.clock.frame % self.every_frames:
            return
        loc = tf.location
        row = Telemetry(
            ctx.clock.frame,
            ctx.clock.sim_time_s,
            loc.x,
            loc.y,
            loc.z,
            tf.rotation.yaw,
            s.speed_kmh,
            s.accel_long_mps2,
            s.accel_lat_mps2,
            s.yaw_rate_dps,
            s.control.throttle,
            s.control.brake,
            s.control.steer,
            s.gear,
            self.event_ids.get(ctx.active_event, 0),
        ).row()
        stamp = ctx.stamp()
        for out in self.outputs:
            out.push(row, stamp)

    def teardown(self, ctx: LoopContext) -> None:
        for out in self.outputs:
            out.close()


class IncidentSystem(BaseSystem):
    """What goes wrong for the driver, whoever causes it: collisions, hard braking, solid
    lines crossed, red lights run. Each becomes a marker with `cause` ("driver" or
    "scenario:<event>"), what was hit, and the car's speed. See core/incidents.py."""

    name = "incidents"

    def __init__(
        self, sensors: IncidentSensors, world: Any, town: Any, ego: EgoVehicle,
        state: DriveState, rec: RecordingConfig,
    ) -> None:  # fmt: skip
        self.sensors = sensors
        self.world = world
        self.town = town
        self.ego = ego
        self.state = state
        self.merge = Cooldown(rec.collision_merge_s, sliding=True)
        self.cool = Cooldown(rec.incident_cooldown_s)
        self.brake = HardBrakeDetector(
            rec.hard_brake_mps2, rec.hard_brake_min_kmh, rec.incident_cooldown_s
        )
        self.red = RedLightWatcher(rec.incident_cooldown_s)
        self._light_before = ""
        self.counts: dict[str, int] = {}

    def _emit(self, ctx: LoopContext, name: str, **info: Any) -> None:
        self.counts[name] = self.counts.get(name, 0) + 1
        loc = self.ego.vehicle.get_location()
        ctx.emit(
            name,
            cause=cause(ctx.active_event),
            speed_kmh=round(self.state.speed_kmh, 1),
            x=round(loc.x, 1),
            y=round(loc.y, 1),
            **info,
        )

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        for hit in self.sensors.drain_collisions():
            if self.merge.ready(hit.other_id, now):
                self._emit(
                    ctx,
                    collision_marker(hit.other_type),
                    other=hit.other_type or "unknown",
                    other_id=hit.other_id,
                    impulse_ns=round(hit.impulse_ns),
                    carla_frame=hit.carla_frame,
                )
        for _ in self.sensors.drain_lane_invasions():
            if self.cool.ready("lane", now):
                self._emit(ctx, markers.LANE_INVASION)
        s = self.state
        if self.brake.update(s.speed_kmh, s.accel_long_mps2, now):
            self._emit(ctx, markers.HARD_BRAKE, decel_mps2=round(-s.accel_long_mps2, 1))
        self._check_red_light(ctx, now)

    def _check_red_light(self, ctx: LoopContext, now: float) -> None:
        loc = self.ego.vehicle.get_location()
        in_junction = bool(self.town.get_waypoint(loc).is_junction)
        if not in_junction:
            state = self.ego.vehicle.get_traffic_light_state()
            self._light_before = (
                str(state).lower() if self.ego.vehicle.is_at_traffic_light() else ""
            )
        if self.red.update(in_junction, self._light_before, now):
            self._emit(ctx, markers.RED_LIGHT_RUN)

    def teardown(self, ctx: LoopContext) -> None:
        self.sensors.stop()
        log.info("incidents: %s", self.counts or "none")


class EventSystem(BaseSystem):
    """Accident events in free drive: when the plan says one is due and the moment is fair
    (right speed, straight road, no junction ahead), arms one event, ticks it, logs the
    driver's first brake / steering reaction after its onset, and cleans up. The event
    classes are in events/hazards.py; timing rules in core/free_plan.py."""

    name = "events"

    def __init__(
        self,
        plan: FreePlan,
        env: Env,
        events_raw: dict[str, dict[str, Any]],
        state: DriveState,
        cfg: FreeEventsConfig,
    ) -> None:
        self.plan = plan
        self.env = env
        self.events_raw = events_raw
        self.state = state
        self.cfg = cfg
        self.active: ShockEvent[Any] | None = None
        self.count = 0
        self.not_fair = 0
        self._reacted: set[str] = set()
        self._steer_at_onset = 0.0

    def tick(self, ctx: LoopContext) -> None:
        now = ctx.clock.sim_time_s
        ev = self.active
        if ev is not None:
            ev.tick(ctx)
            if ev.state is EventState.ARMED and now - ev.armed_at_s > self.cfg.armed_timeout_s:
                ev.abort(ctx, "driver never reached it")
            if ev.state is EventState.ACTIVE:
                self._watch_reaction(ctx, ev)
            if ev.finished:
                self.plan.finished(now, ev.event_type)
                self.active = None
            return
        if not self.plan.due(now):
            return
        loc = self.env.ego.get_location()
        ahead = max(self.cfg.clear_ahead_min_m, self.cfg.clear_ahead_s * self.state.speed_kmh / 3.6)
        clear = road_is_clear(self.env.town, loc, ahead, self.cfg.max_bend_deg)
        if not self.plan.fair(self.state.speed_kmh, clear):
            self.not_fair += 1
            self.plan.postpone(now)
            return
        name = self.plan.pick()
        self.count += 1
        event = registry.create(name, self.events_raw[name], self.env.actors, f"free_{self.count}")
        event.env = self.env
        event.min_onset_kmh = self.cfg.min_speed_kmh
        self._reacted = set()
        self._steer_at_onset = self.state.control.steer
        event.arm(ctx)
        if event.state is EventState.SKIPPED:
            self.plan.postpone(now)  # could not be placed here: try again soon, another type
        else:
            self.active = event

    def _watch_reaction(self, ctx: LoopContext, ev: ShockEvent[Any]) -> None:
        assert ev.onset_time_s is not None
        c = self.state.control
        late_ms = round((ctx.clock.sim_time_s - ev.onset_time_s) * 1000)
        if ev.onset_frame == ctx.clock.frame:
            self._steer_at_onset = c.steer
        if "brake" not in self._reacted and c.brake >= self.cfg.reaction_brake:
            self._reacted.add("brake")
            ctx.emit(markers.REACTION_BRAKE, event=ev.event_type, latency_ms=late_ms)
        if (
            "steer" not in self._reacted
            and abs(c.steer - self._steer_at_onset) >= self.cfg.reaction_steer
        ):
            self._reacted.add("steer")
            ctx.emit(markers.REACTION_STEER, event=ev.event_type, latency_ms=late_ms)

    def teardown(self, ctx: LoopContext) -> None:
        if self.active is not None:
            self.active.abort(ctx, "drive ended")
        log.info("accident events: %d started, %d moments not fair", self.count, self.not_fair)


class SoundSystem(BaseSystem):
    """Engine, road, wind, tyres and ambience follow the car (core/sound_mix.py)."""

    name = "sound"

    def __init__(self, audio: Audio, state: DriveState, cars: NearbyCars | None = None) -> None:
        self.audio = audio
        self.state = state
        self.cars = cars
        self._since_s = 1e9  # seconds since the nearby cars were looked up
        self._heard: list[tuple[float, float]] = []

    def setup(self, ctx: LoopContext) -> None:
        self.audio.open()

    def tick(self, ctx: LoopContext) -> None:
        s = self.state
        side = s.speed_kmh / 3.6 * math.radians(s.yaw_rate_dps)
        car = CarSound(s.speed_kmh, s.control.throttle, s.control.brake, s.gear, side)
        self.audio.set(*mix(car, self.audio.cfg))
        cfg = self.audio.cfg
        if self.cars is not None and cfg.traffic_voices:
            self._since_s += ctx.dt_s
            if self._since_s >= cfg.traffic_refresh_s:
                self._since_s = 0.0
                self._heard = voices(self.cars.sources(), cfg)
            self.audio.set_traffic(self._heard)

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
