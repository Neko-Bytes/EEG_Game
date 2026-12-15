"""The context every system and event receives during a frame.

Lives in core/ (pure Python) so both session/ and events/ can use it without
depending on each other.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .clock import SimClock
from .markers import Marker
from .sinks import MarkerSink


@dataclass
class LoopContext:
    """What every system can see during a tick."""

    clock: SimClock
    markers: MarkerSink
    dt_s: float
    stop_reason: str | None = field(default=None)
    pause_requested: bool = False  # set by input (Esc); the main loop handles it
    resumed: bool = False  # True during the first frame after a pause
    stamp: Callable[[], float] = time.perf_counter  # LSL clock when recording (recording/lsl.py)
    aftermath_s: float = 5.0  # an incident this long after an event ends still counts as its
    _event: str = ""
    _event_until_s: float | None = None

    def emit(self, name: str, **info: Any) -> Marker:
        """Send a marker stamped with the current frame. Returns it for logging/tests."""
        marker = Marker(
            name=name,
            frame=self.clock.frame,
            sim_time_s=self.clock.sim_time_s,
            wall_time_s=time.perf_counter(),
            lsl_time_s=self.stamp(),
            info=dict(info),
        )
        self.markers.write(marker)
        return marker

    @property
    def active_event(self) -> str:
        """Type of the shock event under way or just over ("" = none): incidents (a
        collision) in that time are tagged as caused by the scenario, not the driver."""
        if self._event and (
            self._event_until_s is None or self.clock.sim_time_s <= self._event_until_s
        ):
            return self._event
        return ""

    def begin_event(self, event_type: str) -> None:
        self._event, self._event_until_s = event_type, None

    def end_event(self) -> None:
        """The event is over; its aftermath still counts for aftermath_s seconds."""
        self._event_until_s = self.clock.sim_time_s + self.aftermath_s

    def request_pause(self) -> None:
        """Ask the loop to pause after the current frame (Esc)."""
        self.pause_requested = True

    def request_stop(self, reason: str) -> None:
        """Ask the loop to finish after the current frame."""
        if self.stop_reason is None:
            self.stop_reason = reason

    @property
    def stopping(self) -> bool:
        return self.stop_reason is not None
