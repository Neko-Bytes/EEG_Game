"""Why did a car stop? Used by the traffic audit (sim/traffic_rules.py:StopAudit) to tell
a normal stop (red light, queue, giving way) from a suspicious one."""

from __future__ import annotations

NORMAL = ("red_light", "queue", "pedestrian", "held_full_exit")
SUSPECT = ("in_junction_no_reason", "mid_road_no_reason")


def stop_reason(
    in_junction: bool,
    light_ahead: str,
    gap_ahead_m: float,
    walker_m: float,
    held: bool,
    queue_gap_m: float,
    walker_limit_m: float,
) -> str:
    """light_ahead: "red"/"yellow"/"green"/"" (none within reach); gap_ahead_m: nearest
    car ahead in the lane (-1 = none); walker_m: nearest person (-1 = none)."""
    if held:
        return "held_full_exit"
    if light_ahead in ("red", "yellow"):
        return "red_light"
    if 0 <= gap_ahead_m <= queue_gap_m:
        return "queue"
    if 0 <= walker_m <= walker_limit_m:
        return "pedestrian"
    return "in_junction_no_reason" if in_junction else "mid_road_no_reason"
