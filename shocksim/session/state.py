"""Small shared objects that pass data between systems within one frame.

Each object has one writer: InputSystem writes `control`, WorldWaitSystem writes
`carla_frame` and `speed_kmh`, TelemetrySystem the accelerations, WorldStepSystem writes
`image`, PhotodiodeSink writes `photodiode_on`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..core.markers import Marker, flashes_photodiode
from ..devices.mapping import ControlInput


@dataclass
class DriveState:
    control: ControlInput = field(default_factory=ControlInput)
    image: bytes | None = None  # driver camera, raw BGRA bytes (see sim/ego.py)
    mirrors: dict[str, bytes | None] = field(default_factory=dict)  # mirror name -> picture
    speed_kmh: float = 0.0
    yaw_rate_dps: float = 0.0  # how fast the car turns (for tyre sounds)
    accel_long_mps2: float = 0.0  # written by TelemetrySystem
    accel_lat_mps2: float = 0.0
    gear: str = "D"  # R / N / D, written by VehicleControlSystem
    hint: str = ""  # a short message on screen (e.g. "Slow down to change gear")
    hint_until_s: float = 0.0
    carla_frame: int = 0
    photodiode_on: bool = False


class PhotodiodeSink:
    """A marker sink that lights the photodiode square for a few frames after every
    ONSET (and PHOTODIODE_TEST) marker. Events never touch the display directly.

    delay_frames: how many draws after the marker still show a picture from before
    the event. With the pipelined world step and the display at the start of the
    frame (session/runner.py) that is 1, so the square lights up in the same picture
    as the event, not one frame early or late.
    """

    def __init__(self, state: DriveState, frames_on: int = 6, delay_frames: int = 0) -> None:
        self.state = state
        self.frames_on = frames_on
        self.delay_frames = delay_frames
        self._delay = 0
        self._remaining = 0

    def write(self, marker: Marker) -> None:
        if flashes_photodiode(marker.name):
            self._delay = self.delay_frames
            self._remaining = self.frames_on
            self._update()

    def frame_shown(self) -> None:
        """Call once per displayed frame."""
        if self._delay > 0:
            self._delay -= 1
        elif self._remaining > 0:
            self._remaining -= 1
        self._update()

    def _update(self) -> None:
        self.state.photodiode_on = self._delay == 0 and self._remaining > 0

    def close(self) -> None:
        pass
