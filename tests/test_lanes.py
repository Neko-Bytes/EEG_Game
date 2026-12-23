import random

import pytest

from shocksim.core.idm import IdmParams, acceleration
from shocksim.core.lanes import Car, DriveParams, Lane, LaneNetwork, Obstacle

P = IdmParams(min_gap_m=2.0, time_gap_s=1.5, max_accel_mps2=1.5, comfort_brake_mps2=2.0)
D = DriveParams(
    lookahead_min_m=40.0,
    slow_down_mps2=1.2,
    must_stop_brake_mps2=4.0,
    crawl_mps=0.5,
    participant_claim_s=4.0,
    participant_claim_m=10.0,
    participant_patience_s=5.0,
)
DT = 1 / 30


def net(lanes: list[Lane]) -> LaneNetwork:
    return LaneNetwork(lanes, P, D, random.Random(1))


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


def crossing(**kw: bool) -> list[Lane]:
    """Two one-way streets that cross: 1 -> 2 -> 3 and 11 -> 12 -> 13."""
    return [
        Lane(1, 100.0, 14.0, [2], closed=kw.get("closed", False)),
        Lane(2, 15.0, 14.0, [3], conflicts={12}),
        Lane(3, 300.0, 14.0),
        Lane(11, 100.0, 14.0, [12]),
        Lane(12, 15.0, 14.0, [13], conflicts={2}),
        Lane(13, 300.0, 14.0),
    ]


def covers(n: LaneNetwork, lane: int) -> set[int]:
    return {c.id for c in n.cars.values() if lane in (c.lane, *c.trail)}


def test_car_stops_behind_the_participant() -> None:
    n = net([Lane(1, 100.0, 14.0, [2]), Lane(2, 500.0, 14.0)])
    n.add(Car(1, 1, 5.0, 14.0, 4.5))
    n.obstacles = [Obstacle(2, 60.0, 0.0, 5.0, participant=True)]
    hardest = 0.0
    for _ in range(int(40 / DT)):
        n.step(DT)
        hardest = min(hardest, n.cars[1].accel_mps2)
    assert n.cars[1].speed_mps < 0.1
    assert 0.5 < 55.0 - n.cars[1].s_m < 4.0
    assert hardest > -4.0


def test_car_slows_before_a_lower_limit_and_a_bend() -> None:
    n = net([Lane(1, 200.0, 14.0, [2]), Lane(2, 200.0, 5.0, slow_points=[(50.0, 3.0)])])
    n.add(Car(1, 1, 5.0, 14.0, 4.5))
    entered = at_bend = None
    for _ in range(int(60 / DT)):
        n.step(DT)
        c = n.cars.get(1)
        if c is None:
            break
        assert c.accel_mps2 >= -P.comfort_brake_mps2 - 1e-6
        if c.lane == 2 and entered is None:
            entered = c.speed_mps
        if c.lane == 2 and c.s_m >= 50.0 and at_bend is None:
            at_bend = c.speed_mps
    assert entered is not None and entered < 6.5
    assert at_bend is not None and at_bend < 4.0


def test_light_turning_red_too_late_is_driven_through() -> None:
    lane = Lane(1, 200.0, 14.0, successors=[2])
    n = net([lane, Lane(2, 1000.0, 14.0)])
    n.add(Car(1, 1, 185.0, 14.0, 4.5))
    lane.closed = True
    for _ in range(int(3 / DT)):
        n.step(DT)
        assert n.cars[1].accel_mps2 > -1.0
    assert n.cars[1].lane == 2


def test_follower_sees_the_tail_of_a_car_turning_off() -> None:
    n = net([Lane(1, 100.0, 14.0, [2, 3]), Lane(2, 50.0, 14.0), Lane(3, 50.0, 14.0)])
    n.lanes[2].split_clear_m = {3: 5.0}
    n.lanes[3].split_clear_m = {2: 5.0}
    n.add(Car(1, 3, 6.0, 0.0, 4.5, driven=True))  # stands, tail 1.5 m into the other exit
    n.add(Car(2, 1, 20.0, 14.0, 4.5, route=[2]))
    run(n, 30)
    assert n.cars[2].lane == 1 and n.cars[2].speed_mps < 0.1


def test_crossing_cars_never_share_the_junction() -> None:
    n = net(crossing())
    for i in range(3):
        n.add(Car(i, 1, 60.0 - 20 * i, 12.0, 4.5))
        n.add(Car(10 + i, 11, 60.0 - 20 * i, 12.0, 4.5))
    seen: set[int] = set()
    for _ in range(int(60 / DT)):
        n.step(DT)
        assert not (covers(n, 2) and covers(n, 12))
        seen |= covers(n, 2) | covers(n, 12)
    assert seen == {0, 1, 2, 10, 11, 12}  # nobody waits for ever


def test_a_waiting_car_is_not_starved_by_a_stream() -> None:
    n = net(crossing())
    n.add(Car(1, 1, 90.0, 0.0, 4.5))
    for i in range(12):
        n.add(Car(100 + i, 11, 95.0 - 8 * i, 5.0, 4.5))
    run(n, 25)
    assert 1 not in n.cars or n.cars[1].lane != 1


def participant_at(s: float, speed: float) -> list[Obstacle]:
    """The participant s metres along the street 11 -> 12 -> 13 of crossing()."""
    lane, at = (11, s) if s <= 100 else (12, s - 100) if s <= 115 else (13, s - 115)
    spots = [Obstacle(lane, at, speed, 4.9, participant=True)]
    if lane == 13 and at < 4.9:  # its tail is still in the junction
        spots.append(Obstacle(12, 15.0 + at, speed, 4.9))
    return spots


@pytest.mark.parametrize("start_s", [20.0, 40.0, 50.0, 60.0, 70.0, 80.0])
def test_cars_never_cross_in_front_of_the_participant(start_s: float) -> None:
    n = net(crossing())
    n.add(Car(1, 1, 40.0, 10.0, 4.5))
    s = start_s
    for _ in range(int(14 / DT)):
        s += 9.0 * DT
        n.obstacles = participant_at(s, 9.0)
        n.step(DT)
        if 100.0 < s < 120.0:
            assert not covers(n, 2), f"participant at {s:.0f} m"
    run(n, 10)
    assert n.cars[1].lane == 3


def test_a_participant_pulling_away_goes_first_but_a_parked_one_does_not_block() -> None:
    n = net(crossing())
    n.add(Car(1, 1, 80.0, 6.0, 4.5))
    n.obstacles = participant_at(97.0, 0.0)
    run(n, 2)
    assert n.cars[1].lane == 1 and 12 in n._participant_claims()
    run(n, 20)
    assert n.cars[1].lane == 3


def test_a_car_stopped_by_red_gives_its_reservation_back() -> None:
    n = net(crossing())
    n.add(Car(1, 1, 50.0, 12.0, 4.5))
    run(n, 0.5)
    assert 1 in n._held[2]
    n.lanes[1].closed = True
    n.add(Car(2, 11, 40.0, 12.0, 4.5))
    run(n, 15)
    assert n.cars[1].lane == 1
    assert n.cars[2].lane == 13


def test_car_does_not_block_the_junction_when_the_exit_is_full() -> None:
    n = net(crossing())
    n.add(Car(1, 1, 60.0, 10.0, 4.5))
    n.obstacles = [Obstacle(3, 6.0, 0.0, 4.5)]
    run(n, 30)
    assert n.cars[1].lane == 1 and n.cars[1].speed_mps < 0.1


def test_driven_car_is_advised_but_not_moved() -> None:
    n = net([Lane(1, 100.0, 14.0, [2]), Lane(2, 100.0, 14.0)])
    n.add(Car(1, 1, 5.0, 0.0, 4.5, driven=True))
    n.step(DT)
    assert n.cars[1].s_m == 5.0 and n.cars[1].accel_mps2 > 1.0
    assert n.place(1, 103.0, 8.0)
    assert n.cars[1].lane == 2 and abs(n.cars[1].s_m - 3.0) < 1e-9
    assert n.cars[1].trail == [1]


def test_one_cars_route_does_not_depend_on_other_cars() -> None:
    def lanes_of_car_1(others: int) -> list[int]:
        n = net([Lane(i, 30.0, 10.0, [(i + 1) % 6, (i + 2) % 6]) for i in range(6)])
        n.add(Car(1, 0, 1.0, 0.0, 4.5))
        for k in range(others):
            n.add(Car(50 + k, 3, 5.0 + 10 * k, 0.0, 4.5))
        n.step(DT)
        return n.cars[1].route

    assert lanes_of_car_1(0) == lanes_of_car_1(2)


def test_only_the_first_in_line_may_reserve_the_junction() -> None:
    # 1 leads to 2 (crossed by 12) and 4 (free). A car behind one bound for 2 must not hold 4.
    lanes = [*crossing(), Lane(4, 15.0, 14.0, [3], conflicts={22}), Lane(22, 15.0, 14.0)]
    lanes[0].successors = [2, 4]
    n = net(lanes)
    n.obstacles = [Obstacle(12, 10.0, 0.0, 4.5)]  # keeps lane 2 blocked
    n.add(Car(1, 1, 97.0, 0.0, 4.5, route=[2, 3]))
    n.add(Car(2, 1, 89.0, 0.0, 4.5, route=[4, 3]))
    run(n, 5)
    assert 2 not in n._held.get(4, set())


def test_cars_do_not_stop_inside_a_junction_before_a_short_blocked_link() -> None:
    # junction lane 2, a 10 m link 3 (room for one car), then a second junction, blocked
    n = net(
        [
            Lane(1, 100.0, 14.0, [2]),
            Lane(2, 15.0, 14.0, [3], conflicts={12}),
            Lane(3, 10.0, 14.0, [4]),
            Lane(4, 15.0, 14.0, [5], conflicts={14}),
            Lane(5, 200.0, 14.0),
            Lane(12, 15.0, 14.0),
            Lane(14, 15.0, 14.0),
        ]
    )
    n.obstacles = [Obstacle(14, 10.0, 0.0, 4.5)]
    for i in range(4):
        n.add(Car(i, 1, 80.0 - 12 * i, 8.0, 4.5))
    run(n, 40)
    assert sorted(c.lane for c in n.cars.values()) == [1, 1, 1, 3]
    assert covers(n, 2) == set()


def hardest_brake(n: LaneNetwork, car_id: int, seconds: float) -> float:
    worst = 0.0
    for _ in range(int(seconds / DT)):
        n.step(DT)
        if car_id in n.cars:
            worst = min(worst, n.cars[car_id].accel_mps2)
    return worst


def test_a_bend_hidden_behind_the_car_in_front_is_no_surprise() -> None:
    n = net([Lane(1, 200.0, 25.0, [2]), Lane(2, 200.0, 25.0, slow_points=[(5.0, 4.0)])])
    n.add(Car(1, 1, 130.0, 14.0, 4.5))
    n.add(Car(2, 1, 95.0, 14.0, 4.5))
    assert hardest_brake(n, 2, 25) > -3.0


def test_followers_cross_a_free_junction_without_braking_hard() -> None:
    n = net(crossing())
    for i in range(3):
        n.add(Car(i, 1, 60.0 - 24 * i, 12.0, 4.5))
    assert hardest_brake(n, 1, 15) > -1.5
    assert all(c.lane == 3 for c in n.cars.values())


def test_no_reservation_while_the_car_ahead_still_waits_on_a_tiny_link() -> None:
    # 1 -> 6 (a 2 m link) -> 2 (crossed by 12), or 1 -> 4 (crossed by 22)
    lanes = [
        *crossing(),
        Lane(4, 15.0, 14.0, [3], conflicts={22}),
        Lane(6, 2.0, 14.0, [2]),
        Lane(22, 15.0, 14.0),
    ]
    lanes[0].successors = [6, 4]
    n = net(lanes)
    n.obstacles = [Obstacle(12, 10.0, 0.0, 4.5)]
    n.add(Car(1, 6, 0.1, 0.0, 4.5, route=[2, 3], trail=[1]))
    n.add(Car(2, 1, 93.0, 0.0, 4.5, route=[4, 3]))
    run(n, 5)
    assert 2 not in n._held.get(4, set())


@pytest.mark.parametrize("speed", [8.0, 14.0, 20.0])
def test_stopping_at_a_late_red_brakes_no_harder_than_needed(speed: float) -> None:
    lane = Lane(1, 400.0, speed, successors=[2])
    n = net([lane, Lane(2, 100.0, speed)])
    just_enough_m = speed**2 / (2 * D.must_stop_brake_mps2) + 1.0
    n.add(Car(1, 1, 400.0 - just_enough_m, speed, 4.5))
    lane.closed = True
    assert hardest_brake(n, 1, 20) > -1.6 * D.must_stop_brake_mps2
    assert n.cars[1].lane == 1 and n.cars[1].speed_mps < 0.1
    assert 0.0 <= 400.0 - n.cars[1].s_m < 4.0


def test_followers_give_up_their_reservation_when_the_first_car_loses_its_own() -> None:
    n = net(crossing())
    n.add(Car(1, 1, 70.0, 6.0, 4.5))
    n.add(Car(2, 1, 58.0, 6.0, 4.5))
    run(n, 0.5)
    assert {1, 2} <= n._held[2]
    n._held[2].discard(1)
    n._held[12] = {99}  # someone crossing keeps car 1 waiting
    n.add(Car(99, 12, 10.0, 0.0, 4.5, driven=True))
    n.step(DT)
    assert n._held[2] == set()
