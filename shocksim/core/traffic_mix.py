"""How loud and from where each nearby car is heard. Pure Python, unit-tested.

The N nearest cars each get one sound voice; its volume falls with distance, grows with the
car's speed (moving cars are louder than parked ones) and is panned by the car's bearing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import SoundConfig


@dataclass(frozen=True)
class Source:
    """One car relative to the driver: metres away, bearing in degrees (0 ahead, +90 right)
    and its speed."""

    distance_m: float
    bearing_deg: float
    speed_mps: float


STILL_LEVEL = 0.25  # a stopped car (engine idling) is this loud against one at full speed
FULL_SPEED_MPS = 14.0  # about 50 km/h


def voice(src: Source, cfg: SoundConfig) -> tuple[float, float]:
    """(left, right) volume 0-1 for one car; (0, 0) when out of hearing range."""
    if src.distance_m >= cfg.traffic_hear_m:
        return 0.0, 0.0
    near = 1.0 - src.distance_m / cfg.traffic_hear_m
    level = near * near  # drops off faster than linear, like real sound spreading
    level *= STILL_LEVEL + (1.0 - STILL_LEVEL) * min(1.0, src.speed_mps / FULL_SPEED_MPS)
    level *= cfg.master_pct / 100.0 * cfg.traffic_pct / 100.0
    pan = math.sin(math.radians(src.bearing_deg))  # -1 left .. +1 right
    angle = (pan + 1.0) * math.pi / 4.0  # equal-power pan
    return level * math.cos(angle), level * math.sin(angle)


def voices(sources: list[Source], cfg: SoundConfig) -> list[tuple[float, float]]:
    """One (left, right) pair for each of traffic_voices slots, nearest car first; unused
    slots are silent."""
    nearest = sorted(sources, key=lambda s: s.distance_m)[: cfg.traffic_voices]
    out = [voice(s, cfg) for s in nearest]
    return out + [(0.0, 0.0)] * (cfg.traffic_voices - len(out))
