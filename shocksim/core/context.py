"""The context every system and event receives during a frame.

Lives in core/ (pure Python) so both session/ and events/ can use it without
depending on each other.
"""

from __future__ import annotations

import time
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

    def emit(self, name: str, **info: Any) -> Marker:
        """Send a marker stamped with the current frame. Returns it for logging/tests."""
        marker = Marker(
            name=name,
            frame=self.clock.frame,
            sim_time_s=self.clock.sim_time_s,
            wall_time_s=time.perf_counter(),
            info=dict(info),
        )
        self.markers.write(marker)
        return marker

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
