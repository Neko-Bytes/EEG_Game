"""The participant's car and its driver-eye camera."""

from __future__ import annotations

import logging
import math
import queue
from dataclasses import dataclass
from typing import Any

from ..config import DisplayConfig, EgoConfig, MirrorsConfig
from ..core.response import invert_response
from .traffic import road_spawn_points
from .world import ActorRegistry

log = logging.getLogger(__name__)


def speed_kmh(velocity: Any) -> float:
    return 3.6 * math.sqrt(velocity.x**2 + velocity.y**2 + velocity.z**2)


class DriverCamera:
    """RGB camera at the driver's eyes. In synchronous mode exactly one image arrives
    per world tick; get(frame) returns that tick's raw BGRA bytes (row by row,
    width x height x 4), which the display can draw without a conversion step."""

    def __init__(self, sensor: Any, width: int, height: int) -> None:
        self.sensor = sensor
        self.width = width
        self.height = height
        self._images: queue.Queue = queue.Queue()
        sensor.listen(self._images.put)

    def get(self, frame: int, timeout_s: float = 2.0) -> bytes:
        while True:
            image = self._images.get(timeout=timeout_s)
            if image.frame >= frame:
                return bytes(image.raw_data)
            # an older image left over from before: drop it

    def stop(self) -> None:
        if self.sensor.is_listening:
            self.sensor.stop()


class MirrorCamera:
    """A small rear-facing camera for a mirror. Keeps only the newest picture (raw BGRA
    bytes, width x height), read without waiting: a mirror one frame late is fine."""

    def __init__(self, sensor: Any, width: int, height: int) -> None:
        self.sensor = sensor
        self.width = width
        self.height = height
        self._latest: bytes | None = None
        sensor.listen(self._keep)

    def _keep(self, image: Any) -> None:
        self._latest = bytes(image.raw_data)

    def latest(self) -> bytes | None:
        return self._latest

    def stop(self) -> None:
        if self.sensor.is_listening:
            self.sensor.stop()


def spawn_mirrors(
    world: Any, actors: ActorRegistry, vehicle: Any, cfg: MirrorsConfig, tick_s: float
) -> dict[str, MirrorCamera]:
    import carla

    if not cfg.enabled:
        return {}
    library = world.get_blueprint_library()
    mirrors = {}
    for name, v in cfg.views.items():
        _, _, w, h = v.screen_px
        bp = library.find("sensor.camera.rgb")
        bp.set_attribute("image_size_x", str(w))
        bp.set_attribute("image_size_y", str(h))
        bp.set_attribute("fov", str(v.fov_deg))
        if cfg.every_frames > 1:
            bp.set_attribute("sensor_tick", str(tick_s * cfg.every_frames))
        tf = carla.Transform(
            carla.Location(x=v.x_m, y=v.y_m, z=v.z_m),
            carla.Rotation(yaw=v.yaw_deg, pitch=v.pitch_deg),
        )
        sensor = actors.add(
            world.spawn_actor(bp, tf, attach_to=vehicle, attachment_type=carla.AttachmentType.Rigid)
        )
        mirrors[name] = MirrorCamera(sensor, w, h)
    log.info("mirrors: %s, a new picture every %d frame(s)", ", ".join(mirrors), cfg.every_frames)
    return mirrors


def flat_steering_curve(curve: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Same speed points, but full steering at every speed (no reduction when fast)."""
    return [(speed, 1.0) for speed, _ in curve] or [(0.0, 1.0)]


def apply_handling(vehicle: Any, ego: EgoConfig) -> None:
    """Set the front road-wheel angle at full lock and the brake strength and, if asked,
    remove CARLA's steering reduction at speed, so the car follows the wheel 1:1."""
    import carla

    pc = vehicle.get_physics_control()
    wheels = list(pc.wheels)
    for w in wheels:
        w.max_brake_torque = ego.max_brake_torque_nm
        if w.max_steer_angle > 0:  # only the steered (front) wheels
            w.max_steer_angle = ego.max_steer_angle_deg
    pc.wheels = wheels
    if not ego.steer_reduction_at_speed:
        points = flat_steering_curve([(v.x, v.y) for v in pc.steering_curve])
        pc.steering_curve = [carla.Vector2D(x, y) for x, y in points]
    vehicle.apply_physics_control(pc)
    log.info(
        "handling: steering %.0f deg at full lock, reduction at speed %s, brakes %.0f Nm",
        ego.max_steer_angle_deg,
        "on" if ego.steer_reduction_at_speed else "off",
        ego.max_brake_torque_nm,
    )


def start_transform(town: Any, xy: list[float]) -> Any:
    """The spawn point outside a junction nearest to map position xy (facing along the
    road), so a start place survives small map differences."""
    points = road_spawn_points(town)
    if not points:
        raise LookupError("the map has no spawn points outside junctions")
    return min(points, key=lambda p: math.hypot(p.location.x - xy[0], p.location.y - xy[1]))


@dataclass
class EgoVehicle:
    vehicle: Any
    camera: DriverCamera
    throttle_response: list[list[float]]  # see core/response.py
    mirrors: dict[str, MirrorCamera]

    @classmethod
    def spawn(
        cls,
        world: Any,
        actors: ActorRegistry,
        ego: EgoConfig,
        display: DisplayConfig,
        mirrors: MirrorsConfig | None = None,
        tick_s: float = 0.0,
    ) -> EgoVehicle:
        import carla

        library = world.get_blueprint_library()
        matches = library.filter(ego.blueprint)
        if not matches:
            names = sorted(bp.id for bp in library.filter("vehicle.*"))
            raise LookupError(f"vehicle {ego.blueprint!r} not found; available: {names}")
        bp = matches[0]
        bp.set_attribute("role_name", "hero")
        if bp.has_attribute("color"):
            bp.set_attribute("color", ego.color)

        start = start_transform(world.get_map(), ego.start_places_xy_m[ego.start_place])
        vehicle = actors.add(world.spawn_actor(bp, start))
        # The spectator streams the map and the pedestrian navmesh in (big maps). Use the
        # known start: the new car reports (0, 0, 0) until the world has stepped, and the
        # spectator parked there left Town12's downtown with no pavement (2026-12-11).
        world.get_spectator().set_transform(start)
        apply_handling(vehicle, ego)

        cam_bp = library.find("sensor.camera.rgb")
        cam_bp.set_attribute("image_size_x", str(display.width_px))
        cam_bp.set_attribute("image_size_y", str(display.height_px))
        cam_bp.set_attribute("fov", str(display.fov_deg))
        if display.dlss_enabled:
            cam_bp.set_attribute("enable_dlss", "true")
            cam_bp.set_attribute("dlss_screen_percentage", str(display.dlss_screen_pct))
            log.info("camera: DLSS on, rendering at %.0f%%", display.dlss_screen_pct)
        cam_tf = carla.Transform(
            carla.Location(x=ego.camera_x_m, y=ego.camera_y_m, z=ego.camera_z_m),
            carla.Rotation(pitch=ego.camera_pitch_deg),
        )
        sensor = actors.add(
            world.spawn_actor(
                cam_bp, cam_tf, attach_to=vehicle, attachment_type=carla.AttachmentType.Rigid
            )
        )
        loc = start.location
        log.info("ego %s starts at %s (%.0f, %.0f)", bp.id, ego.start_place, loc.x, loc.y)
        camera = DriverCamera(sensor, display.width_px, display.height_px)
        views = spawn_mirrors(world, actors, vehicle, mirrors, tick_s) if mirrors else {}
        return cls(vehicle, camera, ego.throttle_response, views)

    def apply_control(
        self, steer: float, throttle: float, brake: float, reverse: bool = False
    ) -> None:
        import carla

        carla_throttle = invert_response(self.throttle_response, throttle)
        self.vehicle.apply_control(
            carla.VehicleControl(throttle=carla_throttle, steer=steer, brake=brake, reverse=reverse)
        )

    def bring_spectator(self) -> None:
        """Park CARLA's spectator on this car. Big maps stream in the world and the
        pedestrian navmesh around the spectator (~1 km); it idles at (0, 0) otherwise,
        far from the driver and keeping a second area loaded (Town12, 2026-12-11).
        Only after the world has stepped: a new car reports (0, 0, 0) (spawn() handles
        the start)."""
        self.vehicle.get_world().get_spectator().set_transform(self.vehicle.get_transform())

    def set_autopilot(self, traffic_manager: Any) -> None:
        """Test mode: the Traffic Manager drives the ego car (long unattended runs)."""
        self.vehicle.set_autopilot(True, traffic_manager.get_port())

    def speed_kmh(self) -> float:
        return speed_kmh(self.vehicle.get_velocity())

    def yaw_rate_dps(self) -> float:
        return self.vehicle.get_angular_velocity().z
