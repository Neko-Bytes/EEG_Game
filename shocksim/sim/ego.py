"""The participant's car and its driver-eye camera."""

from __future__ import annotations

import logging
import math
import queue
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..config import DisplayConfig, EgoConfig
from .world import ActorRegistry

log = logging.getLogger(__name__)


def bgra_to_rgb(raw: bytes | memoryview, width: int, height: int) -> np.ndarray:
    """CARLA camera bytes (BGRA) -> (height, width, 3) RGB array."""
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
    return arr[:, :, 2::-1].copy()  # B,G,R -> R,G,B


def speed_kmh(velocity: Any) -> float:
    return 3.6 * math.sqrt(velocity.x**2 + velocity.y**2 + velocity.z**2)


class DriverCamera:
    """RGB camera at the driver's eyes. In synchronous mode exactly one image arrives
    per world tick; get(frame) returns the image for that tick."""

    def __init__(self, sensor: Any, width: int, height: int) -> None:
        self.sensor = sensor
        self.width = width
        self.height = height
        self._images: queue.Queue = queue.Queue()
        sensor.listen(self._images.put)

    def get(self, frame: int, timeout_s: float = 2.0) -> np.ndarray:
        while True:
            image = self._images.get(timeout=timeout_s)
            if image.frame >= frame:
                return bgra_to_rgb(image.raw_data, image.width, image.height)
            # an older image left over from before: drop it

    def stop(self) -> None:
        if self.sensor.is_listening:
            self.sensor.stop()


@dataclass
class EgoVehicle:
    vehicle: Any
    camera: DriverCamera

    @classmethod
    def spawn(
        cls, world: Any, actors: ActorRegistry, ego: EgoConfig, display: DisplayConfig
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

        spawn_points = world.get_map().get_spawn_points()
        if ego.spawn_point >= len(spawn_points):
            raise IndexError(f"spawn_point {ego.spawn_point} too high; map has {len(spawn_points)}")
        vehicle = actors.add(world.spawn_actor(bp, spawn_points[ego.spawn_point]))

        cam_bp = library.find("sensor.camera.rgb")
        cam_bp.set_attribute("image_size_x", str(display.width_px))
        cam_bp.set_attribute("image_size_y", str(display.height_px))
        cam_bp.set_attribute("fov", str(display.fov_deg))
        cam_tf = carla.Transform(
            carla.Location(x=ego.camera_x_m, y=ego.camera_y_m, z=ego.camera_z_m),
            carla.Rotation(pitch=ego.camera_pitch_deg),
        )
        sensor = actors.add(
            world.spawn_actor(
                cam_bp, cam_tf, attach_to=vehicle, attachment_type=carla.AttachmentType.Rigid
            )
        )
        log.info("ego %s spawned at point %d", bp.id, ego.spawn_point)
        return cls(vehicle, DriverCamera(sensor, display.width_px, display.height_px))

    def apply_control(self, steer: float, throttle: float, brake: float) -> None:
        import carla

        self.vehicle.apply_control(
            carla.VehicleControl(throttle=throttle, steer=steer, brake=brake)
        )

    def speed_kmh(self) -> float:
        return speed_kmh(self.vehicle.get_velocity())
