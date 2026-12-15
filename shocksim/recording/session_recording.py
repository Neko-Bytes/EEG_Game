"""Opens every output of one drive: LSL streams and the drive's folder of files."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import RecordingConfig
from ..core.markers import Marker
from ..core.sinks import MarkerSink
from ..core.telemetry import CHANNELS
from .csv_log import CsvMarkerSink, CsvTelemetry, new_session_dir, write_meta

log = logging.getLogger(__name__)


class _Telemetry:
    def push(self, row: list[float], lsl_time_s: float) -> None: ...

    def close(self) -> None: ...


@dataclass
class Recording:
    marker_sinks: list[MarkerSink] = field(default_factory=list)
    telemetry: list[Any] = field(default_factory=list)
    stamp: Callable[[], float] = time.perf_counter
    folder: Path | None = None
    lsl: bool = False

    def write_marker(self, marker: Marker) -> None:  # for callers that need one call
        for s in self.marker_sinks:
            s.write(marker)


def open_recording(
    cfg: RecordingConfig, kind: str, rate_hz: float, data_dir: Path | None = None,
    meta: dict[str, Any] | None = None,
) -> Recording:  # fmt: skip
    """LSL when `cfg.lsl` (and pylsl is installed), files when `cfg.csv`. A failing output
    is logged and skipped: the drive must never stop because a recording could not start."""
    rec = Recording()
    clock_name = "perf_counter"
    if cfg.lsl:
        try:
            from .lsl import LslMarkerSink, LslTelemetry, lsl_clock

            rec.stamp = lsl_clock
            rec.lsl = True
            clock_name = "lsl"
            rec.marker_sinks.append(LslMarkerSink(cfg, session_id=kind))
            rec.telemetry.append(LslTelemetry(cfg, rate_hz / cfg.telemetry_every_frames))
        except Exception:
            log.exception("LSL is not available: markers and telemetry are NOT sent to the EEG")
    if cfg.csv:
        try:
            rec.folder = new_session_dir(data_dir or cfg.data_path(), kind)
            rec.marker_sinks.append(CsvMarkerSink(rec.folder, cfg.marker_offset_s))
            rec.telemetry.append(CsvTelemetry(rec.folder))
            write_meta(
                rec.folder,
                rec.stamp(),
                {
                    "clock": clock_name,
                    "telemetry_channels": list(CHANNELS),
                    "marker_offset_s": cfg.marker_offset_s,
                    "streams": [cfg.marker_stream, cfg.log_stream, cfg.telemetry_stream],
                    **(meta or {}),
                },
            )
            log.info("recording to %s", rec.folder)
        except OSError:
            log.exception("could not create the drive's folder: no files are written")
    return rec
