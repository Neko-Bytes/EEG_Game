import math

from shocksim.core.car_control import CarController, ControlParams
from shocksim.core.lane_graph import Path, Pose

P = ControlParams(
    aim_min_m=4.0,
    aim_time_s=0.6,
    throttle_per_mps2=0.25,
    brake_per_mps2=0.12,
    speed_gain_per_s=1.0,
    max_steer_change_per_s=2.0,
    hold_brake=0.4,
)
DT = 1 / 30
WHEELBASE_M = 2.9
LOCK_DEG = 36.0


def straight_bend_straight(radius_m: float) -> list[Path]:
    a = Path([(-40, 0, 0), (0, 0, 0)])
    rad = [math.radians(d) for d in range(0, 91, 5)]
    b = Path([(radius_m * math.sin(t), radius_m * (1 - math.cos(t)), 0.0) for t in rad])
    c = Path([(radius_m, radius_m, 0), (radius_m, radius_m + 60, 0)])
    return [a, b, c]


def drive(paths: list[Path], speed: float, start_side_m: float = 0.0) -> tuple[float, float]:
    """A simple bicycle model with a slow steering rack; returns the worst sideways error
    after the first 15 m, and the last one."""
    ctl = CarController(P, WHEELBASE_M, LOCK_DEG)
    whole = Path([p for path in paths for p in path.points])
    x, y, yaw, wheel = -40.0, start_side_m, 0.0, 0.0
    worst = side = 0.0
    for _ in range(int((whole.length_m - 10) / speed / DT)):
        s, side = whole.project(x, y)
        if s > 15:
            worst = max(worst, abs(side))
        out = ctl.update(Pose(x, y, 0, math.degrees(yaw)), speed, 0.0, paths, s, DT)
        wheel += (math.radians(LOCK_DEG) * out.steer - wheel) * min(1.0, DT / 0.1)
        x += speed * math.cos(yaw) * DT
        y += speed * math.sin(yaw) * DT
        yaw += speed / WHEELBASE_M * math.tan(wheel) * DT
    return worst, abs(side)


def test_stays_in_lane_through_a_town_corner() -> None:
    worst, last = drive(straight_bend_straight(12.0), speed=5.0)
    assert worst < 0.6 and last < 0.1


def test_stays_in_lane_through_a_fast_bend() -> None:
    worst, last = drive(straight_bend_straight(80.0), speed=13.0)
    assert worst < 0.6 and last < 0.15


def test_returns_to_the_line_without_swinging() -> None:
    _, last = drive([Path([(-40, 0, 0), (100, 0, 0)])], speed=10.0, start_side_m=1.0)
    assert last < 0.05


def test_pedals() -> None:
    path = [Path([(0, 0, 0), (100, 0, 0)])]
    at = Pose(5, 0, 0, 0)
    go = CarController(P, WHEELBASE_M, LOCK_DEG).update(at, 5.0, 1.5, path, 5.0, DT)
    assert go.throttle > 0.3 and go.brake == 0.0
    slow = CarController(P, WHEELBASE_M, LOCK_DEG).update(at, 5.0, -2.0, path, 5.0, DT)
    assert slow.throttle == 0.0 and slow.brake > 0.2
    stand = CarController(P, WHEELBASE_M, LOCK_DEG).update(at, 0.0, 0.0, path, 5.0, DT)
    assert stand.brake == P.hold_brake
