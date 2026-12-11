"""How loud each driving sound is, from what the car does. Pure Python, unit-tested.

Racing games build the engine from a few recorded loops at fixed rpm and crossfade the
two nearest to the engine's rpm; we do the same with synthesised loops (devices/audio.py).
CARLA does not report engine rpm in a useful way for sound, so a simple automatic
gearbox gives it: rpm rises with speed in each gear and drops after a shift up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import SoundConfig
from .gears import NEUTRAL

ROAD, WIND, TYRES, AMBIENCE = "road", "wind", "tyres", "ambience"


@dataclass(frozen=True)
class CarSound:
    """What the sound needs to know about the car this frame."""

    speed_kmh: float
    throttle: float  # driver's pedal 0-1
    brake: float
    gear: str  # R / N / D
    side_accel_mps2: float  # cornering force (speed x turn rate)


def engine_rpm(speed_kmh: float, throttle: float, gear: str, cfg: SoundConfig) -> float:
    """Engine speed for the sound. In N the pedal revs the engine freely."""
    if gear == NEUTRAL:
        return cfg.idle_rpm + throttle * (cfg.redline_rpm - cfg.idle_rpm) * cfg.neutral_rev_share
    v = abs(speed_kmh)
    tops = cfg.gear_top_kmh
    low_kmh = 0.0
    for top in tops:
        if v < top:
            break
        low_kmh = top
    else:
        top = tops[-1] * cfg.last_gear_stretch  # the last gear runs on
    share = (v - low_kmh) / (top - low_kmh) if top > low_kmh else 0.0
    start = cfg.idle_rpm if low_kmh == 0.0 else cfg.upshift_rpm
    rpm = start + share * (cfg.redline_rpm * cfg.gear_end_share - start)
    rpm += throttle * cfg.pull_rpm * (1.0 - share)  # pulling hard holds the revs higher
    return max(cfg.idle_rpm, min(cfg.redline_rpm, rpm))


def layer_weights(rpm: float, layers: list[float]) -> list[float]:
    """Equal-power crossfade between the two loops whose rpm surrounds `rpm`."""
    weights = [0.0] * len(layers)
    if rpm <= layers[0]:
        weights[0] = 1.0
        return weights
    if rpm >= layers[-1]:
        weights[-1] = 1.0
        return weights
    for i in range(len(layers) - 1):
        lo, hi = layers[i], layers[i + 1]
        if lo <= rpm <= hi:
            t = (rpm - lo) / (hi - lo)
            weights[i] = math.cos(t * math.pi / 2)
            weights[i + 1] = math.sin(t * math.pi / 2)
            break
    return weights


def mix(car: CarSound, cfg: SoundConfig) -> tuple[list[float], dict[str, float]]:
    """(volume of each engine loop, volume of road / wind / tyres / ambience), all 0-1,
    with the player's volumes applied."""
    master = cfg.master_pct / 100.0
    rpm = engine_rpm(car.speed_kmh, car.throttle, car.gear, cfg)
    rev = (rpm - cfg.idle_rpm) / (cfg.redline_rpm - cfg.idle_rpm)
    load = cfg.engine_idle_level + (1.0 - cfg.engine_idle_level) * max(car.throttle, 0.5 * rev)
    engine = master * cfg.engine_pct / 100.0 * load
    layers = [engine * w for w in layer_weights(rpm, cfg.engine_layers_rpm)]

    v = abs(car.speed_kmh)
    road = master * cfg.road_pct / 100.0
    braking = 0.0
    if v >= cfg.screech_min_kmh and car.brake > cfg.screech_brake_from:
        braking = (car.brake - cfg.screech_brake_from) / (1.0 - cfg.screech_brake_from)
    side = (abs(car.side_accel_mps2) - cfg.screech_side_mps2) / (
        cfg.screech_side_full_mps2 - cfg.screech_side_mps2
    )
    screech = min(1.0, max(braking, side, 0.0)) if v >= cfg.screech_min_kmh * 0.5 else 0.0
    others = {
        ROAD: road * min(1.0, v / cfg.road_full_kmh),
        WIND: road * min(1.0, (v / cfg.wind_full_kmh) ** 2),
        TYRES: master * cfg.tyres_pct / 100.0 * screech,
        AMBIENCE: master * cfg.ambience_pct / 100.0,
    }
    return layers, others
