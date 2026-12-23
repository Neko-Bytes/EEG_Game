import math

import pytest

from shocksim.core.lane_graph import LaneGraph, Path, RoadLane


def arc(radius_m: float, degrees: int) -> Path:
    """A right-hand bend from (0, 0) heading +x (CARLA's y points right)."""
    rad = [math.radians(d) for d in range(degrees + 1)]
    return Path([(radius_m * math.sin(a), radius_m * (1 - math.cos(a)), 0.0) for a in rad])


def test_pose_and_project_agree_on_a_bend() -> None:
    path = arc(20.0, 90)
    assert path.length_m == pytest.approx(20 * math.pi / 2, abs=0.01)
    p = path.pose(15.0)
    s, side = path.project(p.x, p.y)
    assert s == pytest.approx(15.0, abs=0.01) and abs(side) < 0.01
    assert path.pose(path.length_m).yaw_deg == pytest.approx(89.5, abs=0.1)


def test_project_tells_right_from_left() -> None:
    path = Path([(0, 0, 0), (10, 0, 0)])
    assert path.project(4.0, 1.0) == pytest.approx((4.0, 1.0))
    assert path.project(4.0, -1.0) == pytest.approx((4.0, -1.0))


def test_bends_limit_speed_and_straights_do_not() -> None:
    assert Path([(0, 0, 0), (100, 0, 0)]).curve_speeds(2.0, 6.0) == []
    speeds = [v for _, v in arc(20.0, 90).curve_speeds(2.0, 6.0)]
    assert min(speeds) == pytest.approx(math.sqrt(2.0 * 20.0), rel=0.1)


def test_duplicate_points_are_dropped_and_a_dot_is_refused() -> None:
    assert len(Path([(0, 0, 0), (0, 0, 0), (1, 0, 0)]).points) == 2
    with pytest.raises(ValueError):
        Path([(0, 0, 0), (0, 0, 0)])


def junction() -> LaneGraph:
    def line(*pts: tuple[float, float]) -> Path:
        return Path([(x, y, 0.0) for x, y in pts])

    g = LaneGraph(
        [
            RoadLane(1, line((-50, 0), (-10, 0)), 14.0, [2, 4]),
            RoadLane(2, line((-10, 0), (10, 0)), 14.0, junction=7),
            RoadLane(3, line((0, -10), (0, 10)), 14.0, junction=7),
            RoadLane(4, line((-10, 0), (-4, 1), (-1, 4), (0, 10)), 14.0, junction=7),
            RoadLane(5, line((10, -3.5), (-10, -3.5)), 14.0, junction=7),
        ]
    )
    g.find_conflicts(width_m=2.5)
    return g


def test_crossing_lanes_conflict_and_parallel_or_splitting_ones_do_not() -> None:
    g = junction()
    assert g.lanes[2].conflicts == {3}
    assert g.lanes[3].conflicts == {2, 4, 5}
    assert 3.0 < g.lanes[2].split_clear_m[4] < 15.0


def test_lanes_at_uses_direction() -> None:
    g = junction()
    assert [f[0] for f in g.lanes_at(-30.0, 0.5, 0.0, 2.0, 45.0)] == [1]
    assert g.lanes_at(-30.0, 0.5, 180.0, 2.0, 45.0) == []


def test_a_car_standing_across_the_road_touches_every_lane_under_it() -> None:
    g = junction()
    across = {t.lane: t for t in g.touched(0.0, -1.75, 90.0, 5.0, reach_m=1.8)}
    assert {2, 3, 5} <= set(across)
    assert across[3].along == pytest.approx(1.0) and abs(across[2].along) < 0.01
    straight = {t.lane for t in g.touched(-30.0, 0.0, 0.0, 5.0, reach_m=1.8)}
    assert straight == {1}
    (one,) = g.touched(-30.0, 0.0, 0.0, 5.0, reach_m=1.8)
    assert one.front_m == pytest.approx(22.5) and one.tail_m == pytest.approx(17.5)
