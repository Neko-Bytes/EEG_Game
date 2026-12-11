"""Pipelined CARLA stepping: start step k+1 while the picture of step k is still rendering.

CARLA in synchronous mode does two things per step: simulate (physics, traffic) and
render the camera picture. Done one after the other they took 45 ms per frame with
full traffic on Town10HD; overlapped, 26 ms (measured 2026-12-07, RTX 5060 Ti).

The main loop still owns time: it decides when each step starts (start) and waits
for it to finish (wait). The background thread only makes the blocking world.tick()
call so the loop can collect the previous picture meanwhile. At most one step is in
flight, so the world never runs ahead of the loop.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

log = logging.getLogger(__name__)

# An action applied in loop frame k (wheel input, an event) is simulated in step k and
# its picture is collected in loop frame k + 1 and drawn at the start of frame k + 2.
PIPELINE_DELAY_FRAMES = 1


class PipelinedStepper:
    def __init__(self, tick: Callable[[], int]) -> None:
        self._tick = tick
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="carla-tick")
        self._pending: Future[int] | None = None
        self.last_frame: int | None = None  # CARLA frame number of the last finished step

    def start(self) -> None:
        """Start the next step in the background."""
        if self._pending is not None:
            raise RuntimeError("a step is still running; call wait() first")
        self._pending = self._pool.submit(self._tick)

    def wait(self) -> int | None:
        """Wait for the running step; returns its frame number (None if none was running)."""
        if self._pending is None:
            return None
        pending, self._pending = self._pending, None
        self.last_frame = pending.result()
        return self.last_frame

    def close(self) -> None:
        """Finish any running step (so CARLA can be reset safely) and stop the thread."""
        try:
            self.wait()
        except Exception:
            log.exception("the last CARLA step failed")
        self._pool.shutdown(wait=True)
