from shocksim.core.stop_reason import stop_reason


def r(
    in_junction: bool = False,
    light_ahead: str = "",
    gap_ahead_m: float = -1.0,
    walker_m: float = -1.0,
    held: bool = False,
) -> str:
    return stop_reason(in_junction, light_ahead, gap_ahead_m, walker_m, held, 12.0, 10.0)


def test_reasons() -> None:
    assert r(held=True) == "held_full_exit"
    assert r(light_ahead="red") == "red_light"
    assert r(gap_ahead_m=6.0) == "queue"
    assert r(gap_ahead_m=30.0) == "mid_road_no_reason"
    assert r(walker_m=5.0) == "pedestrian"
    assert r(in_junction=True) == "in_junction_no_reason"
    assert r() == "mid_road_no_reason"
