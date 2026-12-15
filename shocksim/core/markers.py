"""Every marker name sent to the EEG recording, defined in one place.

Markers are plain strings so they read well in LabRecorder and in the eego
software (which accepts string events). Never type a marker string anywhere
else: call these constants and helpers instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Session-level markers
SETUP_OK = "SETUP_OK"
SESSION_START = "SESSION_START"
SESSION_END = "SESSION_END"
SESSION_ABORTED = "SESSION_ABORTED"

BASE_EC_START = "BASE_EC_START"  # eyes-closed baseline
BASE_EC_END = "BASE_EC_END"
BASE_EO_START = "BASE_EO_START"  # eyes-open baseline
BASE_EO_END = "BASE_EO_END"

PRACTICE_START = "PRACTICE_START"
PRACTICE_END = "PRACTICE_END"

FREE_DRIVE_START = "FREE_DRIVE_START"
FREE_DRIVE_END = "FREE_DRIVE_END"
PAUSE_START = "PAUSE_START"  # Esc: the world and the clock stand still
PAUSE_END = "PAUSE_END"

PHOTODIODE_TEST = "PHOTODIODE_TEST"

# What happens to the driver, whoever causes it (see core/incidents.py). The details
# (cause, other party, speed, impulse) go in the marker's info and the log stream.
COLLISION_VEHICLE = "COLLISION_VEHICLE"
COLLISION_PERSON = "COLLISION_PERSON"  # pedestrian or cyclist
COLLISION_OBJECT = "COLLISION_OBJECT"  # building, pole, kerb, prop...
HARD_BRAKE = "HARD_BRAKE"
RED_LIGHT_RUN = "RED_LIGHT_RUN"  # the driver entered a junction on red
LANE_INVASION = "LANE_INVASION"  # crossed a solid line

# The driver's first reaction to a shock event (latency_ms after its ONSET marker)
REACTION_BRAKE = "REACTION_BRAKE"
REACTION_STEER = "REACTION_STEER"

# Lifecycle stages of a shock event (see events/base.py)
STAGE_ARMED = "ARMED"
STAGE_ONSET = "ONSET"
STAGE_END = "END"
STAGE_SKIPPED = "SKIPPED"
EVENT_STAGES = (STAGE_ARMED, STAGE_ONSET, STAGE_END, STAGE_SKIPPED)

CATCH = "catch"  # schedule entry for a harmless look-alike

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def flashes_photodiode(name: str) -> bool:
    """Markers that also flip the on-screen photodiode square (for delay measurement)."""
    return name.endswith("_" + STAGE_ONSET) or name == PHOTODIODE_TEST


def block_start(n: int) -> str:
    return f"BLOCK_{n}_START"


def block_end(n: int) -> str:
    return f"BLOCK_{n}_END"


def survey_start(n: int) -> str:
    return f"SURVEY_{n}_START"


def survey_answer(n: int, question: int, rating: int) -> str:
    return f"SURVEY_{n}_Q{question}_{rating}"


def event_marker(event_type: str, stage: str) -> str:
    """E.g. event_marker("ped_dash", STAGE_ONSET) -> "PED_DASH_ONSET"."""
    if not _NAME_RE.match(event_type):
        raise ValueError(f"event type must be snake_case, got {event_type!r}")
    if stage not in EVENT_STAGES:
        raise ValueError(f"unknown stage {stage!r}; expected one of {EVENT_STAGES}")
    return f"{event_type.upper()}_{stage}"


@dataclass(frozen=True)
class Marker:
    """One timestamped marker, as passed to every sink."""

    name: str
    frame: int
    sim_time_s: float
    wall_time_s: float  # time.perf_counter() when emitted
    lsl_time_s: float = 0.0  # LSL clock when emitted: the one timestamp all outputs share
    info: dict[str, Any] = field(default_factory=dict)
