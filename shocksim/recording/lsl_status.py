"""Watches the LSL link in the background: is an EEG stream on the network, and is a
recorder reading our streams? The launcher and the pause menu show the result."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import replace

from ..config import RecordingConfig
from ..core.lsl_status import LslStatus
from .lsl import announce_streams, consumers_connected

log = logging.getLogger(__name__)


def find_eeg_stream() -> str | None:
    """Name of an EEG-type stream visible on the network, else None."""
    from pylsl import resolve_streams

    for info in resolve_streams(1.0):
        if info.type().upper() == "EEG":
            return str(info.name())
    return None


class LslMonitor:
    """`start()` opens our streams (so other PCs see them from game start) and begins
    polling. `status()` is a cheap read of the latest result, safe to call every frame."""

    def __init__(
        self,
        cfg: RecordingConfig,
        rate_hz: float,
        find_eeg: Callable[[], str | None] = find_eeg_stream,
        consumers: Callable[[], bool] = consumers_connected,
    ) -> None:
        self._cfg = cfg
        self._rate_hz = rate_hz
        self._find_eeg = find_eeg
        self._consumers = consumers
        self._status = LslStatus()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def status(self) -> LslStatus:
        return self._status

    def start(self) -> None:
        if not self._cfg.lsl:
            return
        try:
            announce_streams(self._cfg, self._rate_hz)
        except Exception as exc:
            log.exception("LSL is not available: other computers cannot see the streams")
            self._status = LslStatus(error=str(exc) or type(exc).__name__)
            return
        self._status = LslStatus(streams_live=True)
        log.info("LSL streams are live (waiting for an EEG stream and a recorder)")
        self._thread = threading.Thread(target=self._poll, name="lsl-status", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def poll_once(self) -> None:
        try:
            eeg = self._find_eeg()
            self._status = replace(
                self._status,
                eeg_found=eeg is not None,
                eeg_name=eeg or "",
                recorder_connected=self._consumers(),
            )
        except Exception:
            log.exception("LSL status check failed")

    def _poll(self) -> None:
        while not self._stop.is_set():
            before = self._status
            self.poll_once()
            if self._status != before:
                log.info("LSL status: %s", self._status.text())
            self._stop.wait(self._cfg.status_poll_s)
