"""Small shared objects that pass data between systems within one frame.

Each object has one writer: InputSystem writes `control`, WorldStepSystem writes
`image` and `speed_kmh`, PhotodiodeSink writes `photodiode_on`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.markers import Marker, flashes_photodiode
from ..devices.mapping import ControlInput


@dataclass
class DriveState:
    control: ControlInput = field(default_factory=ControlInput)
    image: Any = None  # (height, width, 3) RGB numpy array from the driver camera
    speed_kmh: float = 0.0
    carla_frame: int = 0
    photodiode_on: bool = False


class PhotodiodeSink:
    """A marker sink that lights the photodiode square for a few frames after every
    ONSET (and PHOTODIODE_TEST) marker. Events never touch the display directly."""

    def __init__(self, state: DriveState, frames_on: int = 6) -> None:
        self.state = state
        self.frames_on = frames_on
        self._remaining = 0

    def write(self, marker: Marker) -> None:
        if flashes_photodiode(marker.name):
            self._remaining = self.frames_on
            self.state.photodiode_on = True

    def frame_shown(self) -> None:
        """Call once per displayed frame."""
        if self._remaining > 0:
            self._remaining -= 1
        self.state.photodiode_on = self._remaining > 0

    def close(self) -> None:
        pass
