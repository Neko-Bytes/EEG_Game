"""The shape of the road network: lane centre lines, where they go next, where they cross.

Plain numbers only (no CARLA): sim/lane_map.py fills this from the CARLA map, tests fill it
by hand. Coordinates and yaw follow CARLA (x, y, z in metres, yaw clockwise seen from above).
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from .signals import angle_diff_deg

Point = tuple[float, float, float]
MIN_STEP_M = 0.05  # points closer together than this are dropped (they have no direction)


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    z: float
    yaw_deg: float


class Path:
    """A lane's centre line, addressed by the distance s along it."""

    def __init__(self, points: Iterable[Point]) -> None:
        kept: list[Point] = []
        for p in points:
            if not kept or math.dist(p[:2], kept[-1][:2]) >= MIN_STEP_M:
                kept.append(p)
        if len(kept) < 2:
            raise ValueError("a path needs at least two different points")
        self.points = kept
        self.s = [0.0]
        for a, b in zip(kept, kept[1:], strict=False):
            self.s.append(self.s[-1] + math.dist(a[:2], b[:2]))
        self.length_m = self.s[-1]

    def pose(self, s_m: float) -> Pose:
        """Position at s; before the start or past the end it continues straight on."""
        i = min(max(bisect_right(self.s, s_m) - 1, 0), len(self.points) - 2)
        a, b = self.points[i], self.points[i + 1]
        t = (s_m - self.s[i]) / (self.s[i + 1] - self.s[i])
        x, y, z = (a[k] + t * (b[k] - a[k]) for k in range(3))
        return Pose(x, y, z, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))

    def project(self, x: float, y: float) -> tuple[float, float]:
        """(s, sideways distance) of the nearest place on the line; + = right of it."""
        best = (math.inf, 0.0, 0.0)
        for i in range(len(self.points) - 1):
            a, b = self.points[i], self.points[i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = self.s[i + 1] - self.s[i]
            t = min(1.0, max(0.0, ((x - a[0]) * dx + (y - a[1]) * dy) / length**2))
            ox, oy = x - (a[0] + t * dx), y - (a[1] + t * dy)
            dist = math.hypot(ox, oy)
            if dist < best[0]:
                side = 1.0 if dx * oy - dy * ox >= 0 else -1.0
                best = (dist, self.s[i] + t * length, side * dist)
        return best[1], best[2]

    def curve_speeds(self, max_side_accel_mps2: float, span_m: float) -> list[tuple[float, float]]:
        """(s, highest comfortable speed) in bends. Bend = heading change over span_m, so one
        noisy point does not make a car brake."""
        out = []
        s = span_m / 2
        while s < self.length_m:
            lo, hi = max(0.0, s - span_m / 2), min(self.length_m, s + span_m / 2)
            turn = math.radians(angle_diff_deg(self.pose(lo).yaw_deg, self.pose(hi).yaw_deg))
            if turn > 0.01:
                out.append((s, math.sqrt(max_side_accel_mps2 * (hi - lo) / turn)))
            s += span_m / 2
        return out


@dataclass(frozen=True)
class Touch:
    """A car body lying on a lane."""

    lane: int
    tail_m: float
    front_m: float
    along: float  # cosine between the car and the lane: 1 = same way, 0 = across, -1 = against


@dataclass
class RoadLane:
    id: int
    path: Path
    speed_limit_mps: float
    successors: list[int] = field(default_factory=list)
    junction: int | None = None
    conflicts: set[int] = field(default_factory=set)  # lanes whose cars would cross this one
    split_clear_m: dict[int, float] = field(default_factory=dict)  # twin lane -> apart after


class LaneGraph:
    def __init__(self, lanes: Iterable[RoadLane], cell_m: float = 25.0) -> None:
        self.lanes = {ln.id: ln for ln in lanes}
        self._cell_m = cell_m
        self._cells: dict[tuple[int, int], set[int]] = defaultdict(set)
        for lane in self.lanes.values():
            s = 0.0
            while s < lane.path.length_m + cell_m / 2:
                p = lane.path.pose(min(s, lane.path.length_m))
                self._cells[self._cell(p.x, p.y)].add(lane.id)
                s += cell_m / 2

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self._cell_m), math.floor(y / self._cell_m)

    def lanes_at(
        self, x: float, y: float, yaw_deg: float, max_side_m: float, max_angle_deg: float
    ) -> list[tuple[int, float, float]]:
        """(lane, s, sideways) of every lane under this place and direction, nearest first.
        Several inside a junction, where lanes lie on top of each other."""
        found = []
        for lane_id in self._near(x, y):
            path = self.lanes[lane_id].path
            s, side = path.project(x, y)
            turned = angle_diff_deg(path.pose(s).yaw_deg, yaw_deg)
            if abs(side) <= max_side_m and turned <= max_angle_deg:
                found.append((lane_id, s, side))
        return sorted(found, key=lambda f: (abs(f[2]), f[0]))

    def _near(self, x: float, y: float) -> set[int]:
        cx, cy = self._cell(x, y)
        near: set[int] = set()
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                near |= self._cells.get((cx + i, cy + j), set())
        return near

    def touched(
        self, x: float, y: float, yaw_deg: float, length_m: float, reach_m: float
    ) -> list[Touch]:
        """Every lane under a car body with its middle at (x, y). reach_m: the lane's centre
        line is closer than this to the car's own centre line."""
        yaw = math.radians(yaw_deg)
        n = max(2, math.ceil(length_m))
        spine = [
            (x + d * math.cos(yaw), y + d * math.sin(yaw))
            for d in (length_m * (i / n - 0.5) for i in range(n + 1))
        ]
        out = []
        for lane_id in sorted(self._near(x, y)):
            path = self.lanes[lane_id].path
            on = [s for s, side in (path.project(*p) for p in spine) if abs(side) <= reach_m]
            if on:
                turned = math.radians(angle_diff_deg(path.pose(max(on)).yaw_deg, yaw_deg))
                out.append(Touch(lane_id, min(on), max(on), math.cos(turned)))
        return out

    def find_conflicts(self, width_m: float, sample_m: float = 1.0) -> None:
        """Fill in conflicts (crossing or merging in a junction) and split_clear_m (lanes that
        start together and part). width_m: centre lines closer than this cannot both be used."""
        by_junction: dict[int, list[int]] = defaultdict(list)
        twins: set[tuple[int, int]] = set()
        for lane in self.lanes.values():
            if lane.junction is not None:
                by_junction[lane.junction].append(lane.id)
            for a in lane.successors:
                twins |= {(a, b) for b in lane.successors if a != b}
        spots = {
            i: self._samples(self.lanes[i].path, sample_m)
            for i in {k for ids in by_junction.values() for k in ids} | {a for a, _ in twins}
        }
        for a, b in twins:
            self.lanes[a].split_clear_m[b] = _parted_after(spots[a], spots[b], width_m, sample_m)
        for ids in by_junction.values():
            for n, a in enumerate(ids):
                for b in ids[n + 1 :]:
                    follows = b in self.lanes[a].successors or a in self.lanes[b].successors
                    if (a, b) in twins or follows:
                        continue
                    if _touch(spots[a], spots[b], width_m):
                        self.lanes[a].conflicts.add(b)
                        self.lanes[b].conflicts.add(a)

    @staticmethod
    def _samples(path: Path, sample_m: float) -> list[tuple[float, float]]:
        n = max(1, math.ceil(path.length_m / sample_m))
        poses = [path.pose(path.length_m * i / n) for i in range(n + 1)]
        return [(p.x, p.y) for p in poses]


def _touch(a: list[tuple[float, float]], b: list[tuple[float, float]], width_m: float) -> bool:
    for k in (0, 1):  # quick test: boxes around both lines apart?
        if min(p[k] for p in a) > max(p[k] for p in b) + width_m:
            return False
        if min(p[k] for p in b) > max(p[k] for p in a) + width_m:
            return False
    return any(math.dist(p, q) < width_m for p in a for q in b)


def _parted_after(
    a: list[tuple[float, float]], b: list[tuple[float, float]], width_m: float, sample_m: float
) -> float:
    for i, (p, q) in enumerate(zip(a, b, strict=False)):
        if math.dist(p, q) >= width_m:
            return i * sample_m
    return min(len(a), len(b)) * sample_m
