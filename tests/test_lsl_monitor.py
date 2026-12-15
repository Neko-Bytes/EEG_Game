from dataclasses import replace

from shocksim.config import load_config
from shocksim.core.lsl_status import READY, WAITING
from shocksim.recording.lsl_status import LslMonitor


def monitor(eeg: str | None, consumers: bool) -> LslMonitor:
    cfg = replace(load_config().session.recording, lsl=True)
    m = LslMonitor(cfg, 30.0, lambda: eeg, lambda: consumers)
    m._status = replace(m.status(), streams_live=True)
    return m


def test_ready_when_eeg_and_recorder_present() -> None:
    m = monitor("FakeEEG", True)
    m.poll_once()
    assert m.status().level() == READY
    assert m.status().eeg_name == "FakeEEG"


def test_waiting_when_only_our_streams_live() -> None:
    m = monitor(None, False)
    m.poll_once()
    assert m.status().level() == WAITING


def test_a_failing_check_keeps_the_last_status() -> None:
    def boom() -> str | None:
        raise OSError("network")

    cfg = load_config().session.recording
    m = LslMonitor(cfg, 30.0, boom, lambda: False)
    m.poll_once()  # logged, not raised
    assert m.status().streams_live is False
