"""Pure maths for making the car answer the pedal in proportion.

CARLA's engine does not: measured on the Lincoln MKZ (2026-12-11), 20% throttle gives
almost nothing and 50% gives only ~22% of full acceleration. A response table lists
(throttle, share of full acceleration) pairs measured on the car; inverting it gives the
throttle that produces a wanted share, so X% pedal = X% of the car's acceleration.
"""

from __future__ import annotations

from collections.abc import Sequence


def check_response_table(table: Sequence[Sequence[float]]) -> str | None:
    """None if the table is usable, else what is wrong with it."""
    if len(table) < 2 or any(len(row) != 2 for row in table):
        return "needs at least two [throttle, response] pairs"
    if tuple(table[0]) != (0.0, 0.0) or tuple(table[-1]) != (1.0, 1.0):
        return "must start at [0, 0] and end at [1, 1]"
    for (x0, y0), (x1, y1) in zip(table, table[1:], strict=False):
        if x1 <= x0 or y1 < y0:
            return "throttle must rise and response must not fall from row to row"
    return None


def invert_response(table: Sequence[Sequence[float]], wanted: float) -> float:
    """Throttle (0..1) that gives `wanted` share (0..1) of full acceleration, by linear
    interpolation between the measured rows. A flat stretch returns its first throttle."""
    wanted = max(0.0, min(1.0, wanted))
    for (x0, y0), (x1, y1) in zip(table, table[1:], strict=False):
        if wanted <= y1:
            if y1 == y0:
                return x0
            return x0 + (x1 - x0) * (wanted - y0) / (y1 - y0)
    return 1.0
