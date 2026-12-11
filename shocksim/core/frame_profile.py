"""Which part of the main loop makes frames slow?

The main loop times every system's tick in each frame and hands the times here.
A frame is "slow" when its work takes longer than one frame at the smoothness
threshold (1/29 s); the system that took the most time in it gets the blame.
A frame that takes much longer (a stall, e.g. CARLA not answering) is reported
at once, so a freeze shows up in the log even if the run is killed afterwards.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field


@dataclass
class FrameProfile:
    slow_frame_s: float  # frame work above this counts as slow
    stall_s: float  # frame work above this is reported at once

    frames: int = 0
    slow_frames: int = 0
    blame: Counter[str] = field(default_factory=Counter)  # slow frames per main culprit
    total_s: Counter[str] = field(default_factory=Counter)  # summed time per system

    def add_frame(self, times_s: dict[str, float]) -> str | None:
        """Record one frame's per-system times. Returns a warning text for a stall."""
        self.frames += 1
        self.total_s.update(times_s)
        work_s = sum(times_s.values())
        if work_s <= self.slow_frame_s:
            return None
        self.slow_frames += 1
        culprit = max(times_s, key=lambda name: times_s[name])
        self.blame[culprit] += 1
        if work_s < self.stall_s:
            return None
        parts = ", ".join(
            f"{name} {1000 * t:.0f} ms" for name, t in sorted(times_s.items(), key=lambda x: -x[1])
        )
        return f"frame stalled for {work_s:.1f} s: {parts}"

    def line(self) -> str:
        if not self.frames:
            return "no frames"
        means = ", ".join(
            f"{name} {1000 * t / self.frames:.1f}" for name, t in self.total_s.most_common()
        )
        blamed = ", ".join(f"{name} {n}" for name, n in self.blame.most_common()) or "none"
        return (
            f"mean ms per frame: {means}; slow frames {self.slow_frames}/{self.frames}, "
            f"mostly in: {blamed}"
        )
