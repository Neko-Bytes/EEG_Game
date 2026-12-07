"""Where markers go. A sink is anything with write(marker) and close().

The session builds one MultiSink (console + CSV + LSL) and every part of the
program emits through it, so a marker can never reach one output and miss another.
"""

from __future__ import annotations

import logging
from typing import Protocol

from .markers import Marker

log = logging.getLogger(__name__)


class MarkerSink(Protocol):
    def write(self, marker: Marker) -> None: ...

    def close(self) -> None: ...


class MultiSink:
    """Fans each marker out to several sinks. One failing sink does not stop the others."""

    def __init__(self, sinks: list[MarkerSink] | None = None) -> None:
        self._sinks: list[MarkerSink] = list(sinks or [])

    def add(self, sink: MarkerSink) -> None:
        self._sinks.append(sink)

    def write(self, marker: Marker) -> None:
        for sink in self._sinks:
            try:
                sink.write(marker)
            except Exception:  # keep recording even if one output breaks
                log.exception("marker sink %r failed on %s", sink, marker.name)

    def close(self) -> None:
        for sink in self._sinks:
            try:
                sink.close()
            except Exception:
                log.exception("closing marker sink %r failed", sink)


class ConsoleSink:
    """Prints markers to the log, for watching a session live."""

    def write(self, marker: Marker) -> None:
        extra = f" {marker.info}" if marker.info else ""
        log.info("[frame %d | %.3f s] %s%s", marker.frame, marker.sim_time_s, marker.name, extra)

    def close(self) -> None:
        pass


class MemorySink:
    """Keeps markers in a list. Used by tests and the event sandbox."""

    def __init__(self) -> None:
        self.markers: list[Marker] = []
        self.closed = False

    @property
    def names(self) -> list[str]:
        return [m.name for m in self.markers]

    def write(self, marker: Marker) -> None:
        self.markers.append(marker)

    def close(self) -> None:
        self.closed = True
