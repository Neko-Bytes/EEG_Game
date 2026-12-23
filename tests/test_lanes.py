import random

from shocksim.core.idm import IdmParams, acceleration
from shocksim.core.lanes import Car, Lane, LaneNetwork

P = IdmParams(min_gap_m=2.0, time_gap_s=1.5, max_accel_mps2=1.5, comfort_brake_mps2=2.0)
DT = 1 / 30


def net(lanes: list[Lane]) -> LaneNetwork:
    return LaneNetwork(lanes, P, random.Random(1))


def run(n: LaneNetwork, seconds: float) -> None:
    for _ in range(int(seconds / DT)):
        n.step(DT)


def test_free_road_approaches_speed_limit_without_exceeding() -> None:
    n = net([Lane(1, 5000.0, 14.0)])
    n.add(Car(1, 1, 5.0, 0.0, 4.5))
    run(n, 60)
    assert 13.0 < n.cars[1].speed_mps <= 14.0


def test_idm_brakes_hard_when_gap_is_tiny_but_not_infinitely() -> None:
    a = acceleration(P, 14.0, 14.0, 3.0, 0.0)
    assert -9.0 <= a < -3.0


def test_follower_keeps_a_gap_behind_a_slow_leader() -> None:
    n = net([Lane(1, 5000.0, 14.0)])
    n.add(Car(1, 1, 60.0, 5.0, 4.5))
    n.add(Car(2, 1, 20.0, 14.0, 4.5))
    n.cars[1].speed_mps = 5.0
    for _ in range(int(40 / DT)):
        n.cars[1].speed_mps = 5.0  # leader holds 5 m/s
        n.step(DT)
        gap = n.cars[1].s_m - 4.5 - n.cars[2].s_m
        assert gap > 0.5, "cars touched"
    assert abs(n.cars[2].speed_mps - 5.0) < 0.5


def test_car_stops_at_closed_lane_end_and_goes_when_opened() -> None:
    lane = Lane(1, 200.0, 14.0, successors=[2], closed=True)
    n = net([lane, Lane(2, 1000.0, 14.0)])
    n.add(Car(1, 1, 5.0, 14.0, 4.5))
    run(n, 40)
    c = n.cars[1]
    assert c.lane == 1 and c.speed_mps < 0.1 and c.s_m <= 200.0
    lane.closed = False
    run(n, 30)
    assert n.cars[1].lane == 2 and n.cars[1].speed_mps > 5.0


def test_stopped_car_waits_in_line_without_overlap() -> None:
    lane = Lane(1, 300.0, 14.0, successors=[2], closed=True)
    n = net([lane, Lane(2, 1000.0, 14.0)])
    for i in range(5):
        n.add(Car(i, 1, 5.0 + 30.0 * (4 - i), 12.0, 4.5))
    for _ in range(int(80 / DT)):
        n.step(DT)
        ordered = sorted(n.cars.values(), key=lambda c: -c.s_m)
        for ahead, behind in zip(ordered, ordered[1:], strict=False):
            assert ahead.s_m - ahead.length_m - behind.s_m > 0, "overlap"
    assert all(c.speed_mps < 0.1 for c in n.cars.values())


def test_cars_follow_their_route_and_leave_at_the_end() -> None:
    n = net([Lane(1, 50.0, 14.0, successors=[2, 3]), Lane(2, 50.0, 14.0), Lane(3, 50.0, 14.0)])
    left: list[int] = []
    n.add(Car(1, 1, 10.0, 10.0, 4.5, route=[3]))
    for _ in range(int(30 / DT)):
        n.step(DT, on_leave=lambda c: left.append(c.id))
        if 1 in n.cars and n.cars[1].lane != 1:
            assert n.cars[1].lane == 3
    assert left == [1]


def test_random_successor_choice_is_reproducible() -> None:
    def lanes_after() -> int:
        n = net(
            [
                Lane(1, 20.0, 14.0, successors=[2, 3, 4]),
                Lane(2, 80.0, 5.0),
                Lane(3, 80.0, 5.0),
                Lane(4, 80.0, 5.0),
            ]
        )
        n.add(Car(1, 1, 5.0, 10.0, 4.5))
        run(n, 4)
        return n.cars[1].lane

    assert lanes_after() == lanes_after()
