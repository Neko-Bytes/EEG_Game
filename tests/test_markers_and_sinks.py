import pytest

from shocksim.core import markers
from shocksim.core.sinks import MemorySink, MultiSink


def test_event_marker_format():
    assert markers.event_marker("ped_dash", markers.STAGE_ONSET) == "PED_DASH_ONSET"
    with pytest.raises(ValueError):
        markers.event_marker("PedDash", markers.STAGE_ONSET)
    with pytest.raises(ValueError):
        markers.event_marker("ped_dash", "START")


def test_emit_stamps_frame_and_time(ctx, sink):
    ctx.clock.advance(ctx.dt_s)
    m = ctx.emit("X", speed=3.0)
    assert (m.frame, m.info) == (1, {"speed": 3.0})
    assert sink.markers == [m]


class Broken:
    def write(self, marker):
        raise RuntimeError("boom")

    def close(self):
        raise RuntimeError("boom")


def test_multisink_survives_a_broken_sink(ctx):
    good = MemorySink()
    multi = MultiSink([Broken(), good])
    ctx.markers = multi
    ctx.emit("A")
    multi.close()
    assert good.names == ["A"] and good.closed
