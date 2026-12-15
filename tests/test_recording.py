import csv
import json
from pathlib import Path

from shocksim.config import load_config
from shocksim.core.markers import Marker
from shocksim.core.telemetry import CHANNELS
from shocksim.recording.csv_log import CsvMarkerSink, CsvTelemetry, describe, new_session_dir
from shocksim.recording.lsl import LslMarkerSink, LslTelemetry


class FakeOutlet:
    def __init__(self) -> None:
        self.samples: list[tuple[list[object], float]] = []

    def push_sample(self, sample: list[object], timestamp: float) -> None:
        self.samples.append((sample, timestamp))


def factory(made: dict[str, FakeOutlet]):  # type: ignore[no-untyped-def]
    def make(name, kind, channels, rate, fmt, source_id):  # type: ignore[no-untyped-def]
        made[name] = FakeOutlet()
        return made[name]

    return make


MARK = Marker("COLLISION_VEHICLE", 120, 4.0, 9.0, 55.5, {"cause": "driver", "speed_kmh": 31})


def test_lsl_markers_plain_name_and_json_details() -> None:
    cfg = load_config().session.recording
    made: dict[str, FakeOutlet] = {}
    LslMarkerSink(cfg, factory(made), "s1").write(MARK)
    sample, ts = made[cfg.marker_stream].samples[0]
    assert sample == ["COLLISION_VEHICLE"] and ts == 55.5 + cfg.marker_offset_s
    detail = json.loads(str(made[cfg.log_stream].samples[0][0][0]))
    assert detail["cause"] == "driver" and detail["frame"] == 120 and detail["session"] == "s1"
    assert made[cfg.log_stream].samples[0][1] == ts  # same timestamp on both streams


def test_lsl_telemetry_row() -> None:
    cfg = load_config().session.recording
    made: dict[str, FakeOutlet] = {}
    LslTelemetry(cfg, 30.0, factory(made)).push([1.0] * len(CHANNELS), 7.0)
    assert made[cfg.telemetry_stream].samples == [([1.0] * len(CHANNELS), 7.0)]


def test_files(tmp_path: Path) -> None:
    folder = new_session_dir(tmp_path, "free_drive")
    sink = CsvMarkerSink(folder)
    sink.write(MARK)
    tel = CsvTelemetry(folder)
    tel.push([0.5] * len(CHANNELS), 55.5)
    sink.close()
    tel.close()
    rows = list(csv.reader((folder / "events.csv").open(encoding="utf-8")))
    assert rows[1][3] == "COLLISION_VEHICLE" and rows[1][4] == "driver"
    assert "COLLISION_VEHICLE" in (folder / "timeline.txt").read_text(encoding="utf-8")
    assert len(list(csv.reader((folder / "telemetry.csv").open(encoding="utf-8")))) == 2


def test_describe_reads_well() -> None:
    line = describe(MARK)
    assert line.startswith("00:00:04.000") and "cause=driver" in line
