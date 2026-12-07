"""Simulation clock: one tick = one rendered frame."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SimClock:
    """Counts frames and simulated seconds.

    Advanced exactly once per main-loop iteration, after the world has stepped,
    so every system sees the same frame number during a tick.
    """

    frame: int = 0
    sim_time_s: float = 0.0

    def advance(self, dt_s: float) -> None:
        if dt_s <= 0:
            raise ValueError("dt_s must be positive")
        self.frame += 1
        self.sim_time_s += dt_s
