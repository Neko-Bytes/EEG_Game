import pytest

from shocksim.session.loop import MainLoop
from shocksim.session.systems import BaseSystem


class Recorder(BaseSystem):
    def __init__(self, name, log, fail_on_frame=None, stop_on_frame=None):
        self.name, self.log = name, log
        self.fail_on_frame, self.stop_on_frame = fail_on_frame, stop_on_frame

    def setup(self, ctx):
        self.log.append(f"setup {self.name}")

    def tick(self, ctx):
        self.log.append(f"tick {self.name} {ctx.clock.frame}")
        if ctx.clock.frame == self.fail_on_frame:
            raise RuntimeError("fail")
        if ctx.clock.frame == self.stop_on_frame:
            ctx.request_stop("done")

    def teardown(self, ctx):
        self.log.append(f"teardown {self.name}")


def test_order_and_teardown(ctx):
    log = []
    loop = MainLoop([Recorder("a", log), Recorder("b", log)], ctx)
    assert loop.run(max_frames=2) == "max_frames"
    assert log == [
        "setup a",
        "setup b",
        "tick a 0",
        "tick b 0",
        "tick a 1",
        "tick b 1",
        "teardown b",
        "teardown a",
    ]
    assert ctx.clock.frame == 2


def test_duration_limit(ctx):
    MainLoop([Recorder("a", [])], ctx).run(duration_s=1.0)
    assert ctx.clock.frame == 60


def test_system_can_stop_loop(ctx):
    log = []
    assert MainLoop([Recorder("a", log, stop_on_frame=3)], ctx).run() == "done"
    assert ctx.clock.frame == 4


def test_teardown_runs_after_error(ctx):
    log = []
    loop = MainLoop([Recorder("a", log), Recorder("b", log, fail_on_frame=1)], ctx)
    with pytest.raises(RuntimeError):
        loop.run(max_frames=5)
    assert log[-2:] == ["teardown b", "teardown a"]


def test_unique_names(ctx):
    with pytest.raises(ValueError):
        MainLoop([Recorder("a", []), Recorder("a", [])], ctx)


def test_profile_times_each_system(ctx):
    from shocksim.core.frame_profile import FrameProfile

    ticks = iter([0.0, 0.01, 0.01, 0.05] * 2)  # a: 10 ms, b: 40 ms per frame
    profile = FrameProfile(slow_frame_s=0.0345, stall_s=1.0)
    loop = MainLoop(
        [Recorder("a", []), Recorder("b", [])], ctx, profile=profile, clock=lambda: next(ticks)
    )
    loop.run(max_frames=2)
    assert profile.frames == 2
    assert profile.blame == {"b": 2}
