"""LSL outlets: the way the game's markers and driving data reach the EEG recording.

LabRecorder on the EEG laptop saves these streams together with the eego's EEG in one XDF
file and corrects the clock difference between the two PCs, so nothing here syncs clocks.
What matters is that every sample carries the LSL clock time of the moment it happened
(`lsl_clock()`), taken once in `LoopContext.emit` and shared by every output.

Three streams:
  marker_stream     string markers, the plain marker name only (what eego/EEG tools expect)
  log_stream        the same markers with all details as one JSON line, same timestamp
  telemetry_stream  float32 row per frame (core/telemetry.py CHANNELS)

pylsl is imported only inside functions, so tests and machines without it still work; the
outlets are made by a factory that tests replace.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any, Protocol

from ..config import RecordingConfig
from ..core.markers import Marker
from ..core.telemetry import CHANNELS

log = logging.getLogger(__name__)


class Outlet(Protocol):
    def push_sample(self, sample: list[Any], timestamp: float) -> None: ...


OutletFactory = Callable[[str, str, list[str], float, str, str], Outlet]


def lsl_clock() -> float:
    """The LSL clock, in seconds (the one LabRecorder aligns between computers)."""
    from pylsl import local_clock

    return float(local_clock())


_OUTLETS: dict[tuple[str, str, float], Outlet] = {}


def make_outlet(
    name: str, kind: str, channels: list[str], rate_hz: float, fmt: str, source_id: str
) -> Outlet:
    """One outlet per stream for the whole program: the second drive reuses the first
    drive's outlet, so a recorder on another PC keeps its connection between drives."""
    key = (name, source_id, rate_hz)
    if key in _OUTLETS:
        return _OUTLETS[key]
    from pylsl import StreamInfo, StreamOutlet

    info = StreamInfo(name, kind, len(channels), rate_hz, fmt, source_id)  # type: ignore[arg-type]
    labels = info.desc().append_child("channels")
    for label in channels:
        labels.append_child("channel").append_child_value("label", label)
    outlet: Outlet = StreamOutlet(info)  # type: ignore[assignment]
    _OUTLETS[key] = outlet
    return outlet


def consumers_connected() -> bool:
    """True when something (LabRecorder, another PC) is reading any of our streams."""
    return any(bool(getattr(o, "have_consumers", lambda: False)()) for o in _OUTLETS.values())


def announce_streams(cfg: RecordingConfig, rate_hz: float) -> None:
    """Create the three streams now (game start), so other computers see them at once."""
    LslMarkerSink(cfg)
    LslTelemetry(cfg, rate_hz / cfg.telemetry_every_frames)


class LslMarkerSink:
    """MarkerSink: plain marker name on the marker stream, JSON details on the log stream."""

    def __init__(
        self, cfg: RecordingConfig, factory: OutletFactory = make_outlet, session_id: str = ""
    ) -> None:
        sid = cfg.source_id
        self._marks = factory(cfg.marker_stream, "Markers", ["marker"], 0.0, "string", sid)
        self._log = factory(cfg.log_stream, "Log", ["json"], 0.0, "string", sid + "_log")
        self._offset_s = cfg.marker_offset_s
        self._session_id = session_id
        log.info("LSL markers: streams %s and %s", cfg.marker_stream, cfg.log_stream)

    def write(self, marker: Marker) -> None:
        ts = marker.lsl_time_s + self._offset_s
        self._marks.push_sample([marker.name], ts)
        detail = {
            "marker": marker.name,
            "frame": marker.frame,
            "sim_time_s": round(marker.sim_time_s, 4),
            "session": self._session_id,
            **marker.info,
        }
        self._log.push_sample([json.dumps(detail, default=str)], ts)

    def close(self) -> None:
        pass


class LslTelemetry:
    """One float row per call on the telemetry stream."""

    def __init__(
        self, cfg: RecordingConfig, rate_hz: float, factory: OutletFactory = make_outlet
    ) -> None:
        sid = cfg.source_id + "_telemetry"
        self._out = factory(
            cfg.telemetry_stream, "Telemetry", list(CHANNELS), rate_hz, "float32", sid
        )
        log.info("LSL telemetry: stream %s, %d channels", cfg.telemetry_stream, len(CHANNELS))

    def push(self, row: list[float], lsl_time_s: float) -> None:
        self._out.push_sample(row, lsl_time_s)

    def close(self) -> None:
        pass
