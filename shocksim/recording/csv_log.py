"""The drive's files, one folder per drive: <data_dir>/<date_time>_<kind>/

  events.csv     every marker: LSL time, sim time, frame, name, cause, details (JSON)
  timeline.txt   the same for reading: one line per marker, in plain words
  telemetry.csv  the car's state every frame (core/telemetry.py CHANNELS)
  meta.json      when and how the drive was recorded (clock offsets, settings, git commit)

Backup and cross-check for the XDF: events.csv and telemetry.csv carry the same LSL
timestamps as the streams.
"""

from __future__ import annotations

import csv
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from ..config import REPO_ROOT
from ..core.incidents import DRIVER
from ..core.markers import Marker
from ..core.telemetry import CHANNELS


def new_session_dir(data_dir: Path, kind: str, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M%S")
    path = data_dir / f"{stamp}_{kind}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def describe(marker: Marker) -> str:
    """One readable line: 00:03:12.450  COLLISION_VEHICLE  cause=driver other=..."""
    t = marker.sim_time_s
    clock = f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
    details = "  ".join(f"{k}={v}" for k, v in marker.info.items())
    return f"{clock}  frame {marker.frame:<7d} {marker.name:<22s} {details}".rstrip()


class CsvMarkerSink:
    def __init__(self, folder: Path, offset_s: float = 0.0) -> None:
        self._csv_file: TextIO = open(folder / "events.csv", "w", newline="", encoding="utf-8")
        self._csv = csv.writer(self._csv_file)
        self._csv.writerow(["lsl_time_s", "sim_time_s", "frame", "marker", "cause", "details"])
        self._text: TextIO = open(folder / "timeline.txt", "w", encoding="utf-8")
        self._offset_s = offset_s

    def write(self, marker: Marker) -> None:
        info = dict(marker.info)
        who = info.get("cause", "")
        self._csv.writerow(
            [
                f"{marker.lsl_time_s + self._offset_s:.6f}",
                f"{marker.sim_time_s:.4f}",
                marker.frame,
                marker.name,
                who,
                json.dumps(info, default=str),
            ]
        )
        self._text.write(describe(marker) + "\n")
        self._csv_file.flush()  # a crash must not lose the markers
        self._text.flush()

    def close(self) -> None:
        self._csv_file.close()
        self._text.close()


class CsvTelemetry:
    def __init__(self, folder: Path, flush_every: int = 30) -> None:
        self._file: TextIO = open(folder / "telemetry.csv", "w", newline="", encoding="utf-8")
        self._csv = csv.writer(self._file)
        self._csv.writerow(["lsl_time_s", *CHANNELS])
        self._n = 0
        self._flush_every = flush_every

    def push(self, row: list[float], lsl_time_s: float) -> None:
        self._csv.writerow([f"{lsl_time_s:.6f}", *(f"{v:.4f}" for v in row)])
        self._n += 1
        if self._n % self._flush_every == 0:
            self._file.flush()

    def close(self) -> None:
        self._file.close()


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def write_meta(folder: Path, lsl_now_s: float, extra: dict[str, Any]) -> None:
    """lsl_now_s and unix_now_s are read at the same moment, so this drive's LSL times
    can be turned into wall-clock times later."""
    meta = {
        "started_iso": datetime.now().isoformat(timespec="milliseconds"),
        "lsl_time_at_start_s": lsl_now_s,
        "unix_time_at_start_s": time.time(),
        "git_commit": git_commit(),
        "cause_values": f"'{DRIVER}' or 'scenario:<event type>'",
        **extra,
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
