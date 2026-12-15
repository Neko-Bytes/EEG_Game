"""Sensors on the driver's car for what goes wrong: collisions and crossed solid lines.

CARLA calls the callbacks on its own thread, so they only copy the few numbers needed into a
queue; `drain()` is called from the main loop (session/drive.py:IncidentSystem), which
decides what each one means (core/incidents.py).
"""

from __future__ import annotations

import logging
import math
import queue
from dataclasses import dataclass
from typing import Any

from .world import ActorRegistry

log = logging.getLogger(__name__)
SOLID_MARKINGS = ("Solid", "SolidSolid", "SolidBroken", "BrokenSolid")


@dataclass(frozen=True)
class RawCollision:
    carla_frame: int
    other_id: int
    other_type: str
    impulse_ns: float  # size of the collision impulse, N*s


@dataclass(frozen=True)
class RawLaneInvasion:
    carla_frame: int
    markings: tuple[str, ...]


class IncidentSensors:
    def __init__(self, collision: Any, lane: Any | None) -> None:
        self._collision = collision
        self._lane = lane
        self._hits: queue.SimpleQueue[RawCollision] = queue.SimpleQueue()
        self._lines: queue.SimpleQueue[RawLaneInvasion] = queue.SimpleQueue()
        collision.listen(self._on_collision)
        if lane is not None:
            lane.listen(self._on_lane)

    @classmethod
    def spawn(
        cls, world: Any, actors: ActorRegistry, vehicle: Any, lane_sensor: bool = True
    ) -> IncidentSensors:
        import carla

        library = world.get_blueprint_library()
        rigid = carla.AttachmentType.Rigid
        tf = carla.Transform()
        collision = actors.add(
            world.spawn_actor(
                library.find("sensor.other.collision"), tf, attach_to=vehicle, attachment_type=rigid
            )
        )
        lane = None
        if lane_sensor:
            lane = actors.add(
                world.spawn_actor(
                    library.find("sensor.other.lane_invasion"),
                    tf,
                    attach_to=vehicle,
                    attachment_type=rigid,
                )
            )
        return cls(collision, lane)

    def _on_collision(self, event: Any) -> None:  # CARLA's thread
        other = event.other_actor
        imp = event.normal_impulse
        self._hits.put(
            RawCollision(
                event.frame,
                other.id if other is not None else 0,
                other.type_id if other is not None else "",
                math.sqrt(imp.x**2 + imp.y**2 + imp.z**2),
            )
        )

    def _on_lane(self, event: Any) -> None:  # CARLA's thread
        kinds = tuple(str(m.type) for m in event.crossed_lane_markings)
        self._lines.put(RawLaneInvasion(event.frame, kinds))

    def drain_collisions(self) -> list[RawCollision]:
        return _drain(self._hits)

    def drain_lane_invasions(self) -> list[RawLaneInvasion]:
        return [e for e in _drain(self._lines) if any(k in SOLID_MARKINGS for k in e.markings)]

    def stop(self) -> None:
        for sensor in (self._collision, self._lane):
            if sensor is None:
                continue
            try:
                sensor.stop()
            except RuntimeError:  # already gone
                pass


def _drain(q: queue.SimpleQueue[Any]) -> list[Any]:
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items
