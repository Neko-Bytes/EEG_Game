"""Recorded sound packs: which recording feeds each engine loop, and by how much it is
resampled. Pure Python, unit-tested; devices/audio.py loads the files.

A pack is a folder `assets/sounds/<name>/` with a `pack.yaml`:

    credits: "who recorded it, licence, link"
    engine:                       # loops of an engine at a steady, known rpm
      - {file: idle.ogg, rpm: 850}
      - {file: cruise.ogg, rpm: 2500}
    traffic: {file: car_pass.ogg}   # another car driving by (optional)
    ambience: {file: city.ogg}      # distant city (optional)
    road: {file: road.ogg}          # tyre roar on asphalt (optional)

Anything left out falls back to the synthesised sound of devices/audio.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from ..config import REPO_ROOT

SYNTH = "synth"
MIN_RATIO = 0.75  # resampling below this sounds like a tape slowing down
MAX_RATIO = 1.4  # above this the engine turns into a chipmunk


@dataclass(frozen=True)
class EngineSource:
    file: str
    rpm: float


@dataclass(frozen=True)
class Pack:
    name: str
    credits: str
    engine: list[EngineSource]
    traffic: str | None
    ambience: str | None
    road: str | None


def parse_pack(name: str, data: dict) -> Pack:
    """A Pack from pack.yaml's content; raises ValueError naming the problem."""
    engine = [EngineSource(str(e["file"]), float(e["rpm"])) for e in data.get("engine", [])]
    if any(e.rpm <= 0 for e in engine):
        raise ValueError(f"pack {name}: engine rpm must be positive")

    def one(key: str) -> str | None:
        entry = data.get(key)
        return str(entry["file"]) if entry else None

    return Pack(
        name, str(data.get("credits", "")), engine, one("traffic"), one("ambience"), one("road")
    )


def pick_source(target_rpm: float, sources: list[EngineSource]) -> tuple[EngineSource, float]:
    """The recording closest to target_rpm (in pitch) and the resample ratio to use.
    The ratio is target / source, kept within MIN_RATIO..MAX_RATIO."""
    best = min(sources, key=lambda s: abs(math.log(target_rpm / s.rpm)))
    ratio = max(MIN_RATIO, min(MAX_RATIO, target_rpm / best.rpm))
    return best, ratio


def recorded_packs(folder: Path = REPO_ROOT / "assets" / "sounds") -> list[str]:
    """Names of the packs on disk (folders holding a pack.yaml), sorted."""
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if (p / "pack.yaml").is_file())
