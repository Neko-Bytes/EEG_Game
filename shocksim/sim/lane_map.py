"""CARLA map -> core.lane_graph.LaneGraph.

Only reads the map object, so it also works without a CARLA server:
`carla.Map("name", xodr_text)` gives the same answers.
"""

from __future__ import annotations

import logging
import math
import xml.etree.ElementTree as ET
from typing import Any

from ..config import TrafficModelConfig
from ..core.lane_graph import LaneGraph, Path, RoadLane

log = logging.getLogger(__name__)

TO_MPS = {"m/s": 1.0, "mph": 0.44704, "km/h": 1 / 3.6}


def road_speed_limits(xodr: str) -> dict[int, float]:
    """road id -> speed limit in m/s, for the roads that state one."""
    out = {}
    for road in ET.fromstring(xodr).iter("road"):
        speed = road.find("type/speed")
        if speed is None:
            continue
        try:
            value = float(speed.get("max", ""))
        except ValueError:  # "no limit" / "undefined"
            continue
        if value > 0:
            out[int(road.get("id", "-1"))] = value * TO_MPS.get(speed.get("unit", "m/s"), 1.0)
    return out


def build_lane_graph(carla_map: Any, cfg: TrafficModelConfig) -> LaneGraph:
    limits = road_speed_limits(carla_map.to_opendrive())
    starts: dict[tuple[int, int, int], Any] = {}
    nexts: dict[tuple[int, int, int], dict[tuple[int, int, int], Any]] = {}

    for a, b in carla_map.get_topology():
        starts.setdefault(_key(a), a)
        starts.setdefault(_key(b), b)
        if _key(a) != _key(b):
            nexts.setdefault(_key(a), {})[_key(b)] = b
    ids = {k: n for n, k in enumerate(sorted(starts))}
    lanes, gaps = [], 0
    skipped: dict[int, list[int]] = {}  # lanes without length -> what follows them
    for k, wp in starts.items():
        way = _walk(wp, cfg.lane_point_every_m)
        points = [_xyz(w) for w in way]
        after = list(nexts.get(k, {}).values())
        if after:  # close the gap to where the next lane starts
            points.append(_xyz(after[0]))
            gaps += math.dist(points[-1], points[-2]) > 3 * cfg.lane_point_every_m
        try:
            path = Path(points)
        except ValueError:
            skipped[ids[k]] = [ids[n] for n in nexts.get(k, {})]
            continue
        lanes.append(
            RoadLane(
                ids[k],
                path,
                limits.get(wp.road_id, cfg.default_speed_limit_mps),
                sorted(ids[n] for n in nexts.get(k, {})),
                junction=wp.junction_id if wp.is_junction else None,
            )
        )
    if gaps:
        log.warning("lane map: %d lanes end far from where the next one starts", gaps)
    for ln in lanes:
        ln.successors = sorted(_bridge(ln.successors, skipped))
    graph = LaneGraph(lanes)
    graph.find_conflicts(cfg.conflict_width_m)
    log.info(
        "lane map: %d lanes, %.1f km, %d in junctions, %d dead ends, %d without length (bridged)",
        len(lanes),
        sum(ln.path.length_m for ln in lanes) / 1000,
        sum(ln.junction is not None for ln in lanes),
        sum(not ln.successors for ln in lanes),
        len(skipped),
    )
    return graph


def _bridge(successors: list[int], skipped: dict[int, list[int]]) -> set[int]:
    """Replace lanes without length by what comes after them."""
    out: set[int] = set()
    seen: set[int] = set()
    todo = list(successors)
    while todo:
        lane_id = todo.pop()
        if lane_id not in skipped:
            out.add(lane_id)
        elif lane_id not in seen:
            seen.add(lane_id)
            todo += skipped[lane_id]
    return out


def _key(wp: Any) -> tuple[int, int, int]:
    return wp.road_id, wp.section_id, wp.lane_id


def _walk(start: Any, step_m: float) -> list[Any]:
    """Waypoints along one lane. Not next_until_lane_end(): that raises "distance > 0.0" when
    a step lands exactly on the lane's end."""
    way = [start]
    while True:
        try:
            ahead = way[-1].next(step_m)
        except RuntimeError:  # standing exactly on the end
            return way
        same = [w for w in ahead if _key(w) == _key(start)]
        if not same or same[0].transform.location.distance(way[-1].transform.location) < 0.01:
            return way
        way.append(same[0])


def _xyz(wp: Any) -> tuple[float, float, float]:
    p = wp.transform.location
    return p.x, p.y, p.z
