from shocksim.core.frame_profile import FrameProfile


def test_fast_frames_are_not_slow() -> None:
    p = FrameProfile(slow_frame_s=0.0345, stall_s=1.0)
    assert p.add_frame({"display": 0.005, "world_wait": 0.02}) is None
    assert p.slow_frames == 0 and p.frames == 1


def test_slow_frame_blames_the_biggest_part() -> None:
    p = FrameProfile(slow_frame_s=0.0345, stall_s=1.0)
    assert p.add_frame({"display": 0.03, "world_wait": 0.01}) is None
    p.add_frame({"display": 0.005, "world_wait": 0.04})
    p.add_frame({"display": 0.002, "world_wait": 0.05})
    assert p.slow_frames == 3
    assert p.blame == {"display": 1, "world_wait": 2}
    assert "slow frames 3/3, mostly in: world_wait 2, display 1" in p.line()


def test_stall_is_reported_with_the_parts() -> None:
    p = FrameProfile(slow_frame_s=0.0345, stall_s=1.0)
    msg = p.add_frame({"display": 0.004, "world_wait": 5.0})
    assert msg is not None
    assert msg.startswith("frame stalled for 5.0 s: world_wait 5000 ms")


def test_line_without_frames() -> None:
    assert FrameProfile(0.0345, 1.0).line() == "no frames"
