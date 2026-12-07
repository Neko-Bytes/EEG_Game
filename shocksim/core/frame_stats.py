"""Frame-time statistics for the run log: did the display keep up?

The ROADMAP's test for a smooth drive: at least 99% of frames at 29 fps or faster,
which means each frame took at most 1/29 s (34.5 ms) from the one before.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FrameSummary:
    frames: int
    mean_fps: float
    worst_frame_ms: float
    p99_frame_ms: float  # 99% of frames were at least this fast
    share_at_min_fps: float  # 0-1: share of frames at min_fps or faster
    min_fps: float

    def line(self) -> str:
        return (
            f"{self.frames} frames, mean {self.mean_fps:.1f} fps, "
            f"{100 * self.share_at_min_fps:.2f}% of frames at {self.min_fps:.0f}+ fps, "
            f"99th percentile frame {self.p99_frame_ms:.1f} ms, worst {self.worst_frame_ms:.1f} ms"
        )


def summarize(frame_times_s: list[float], min_fps: float) -> FrameSummary:
    """frame_times_s: time between consecutive frames on the screen, in seconds."""
    if not frame_times_s:
        return FrameSummary(0, 0.0, 0.0, 0.0, 0.0, min_fps)
    ordered = sorted(frame_times_s)
    n = len(ordered)
    limit_s = 1.0 / min_fps
    p99 = ordered[min(n - 1, int(0.99 * n))]
    return FrameSummary(
        frames=n,
        mean_fps=n / sum(ordered),
        worst_frame_ms=1000 * ordered[-1],
        p99_frame_ms=1000 * p99,
        share_at_min_fps=sum(1 for t in ordered if t <= limit_s) / n,
        min_fps=min_fps,
    )
