"""Green-biased traffic lights in CARLA (the decisions live in core/signals.py).

    manager = SignalManager(sim.world, cfg.signals)
    manager.step(view, speed_mps, now_s)   # every cfg.step_every_s, between world wait and step

When the driver gets within decide_distance_m of a stop line, the light group is frozen and
set so that the driver's lights show green (or red, see SignalPlan) and the crossing lights
show the opposite. Once the driver is through, the group is unfrozen and goes back to CARLA's
own cycle. Cars from CARLA's Traffic Manager obey whatever the lights show.

UNVERIFIED on the PC (2026-12-23): freeze() on a single light and get_stop_waypoints() are
from the CARLA API docs; tools/traffic_spike.py checks them. Update sim/CLAUDE.md afterwards.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..config import SignalConfig
from ..core.signals import ManagedLight, Show, SignalPlan, StopPoint, distance_ahead_m
from .traffic import DriverView

log = logging.getLogger(__name__)


@dataclass
class _Group:
    key: int
    mine: list[Any]  # lights that control the driver's lane
    others: list[Any]  # the rest of the junction
    stops: list[StopPoint]  # stop lines of `mine`
    managed: ManagedLight
    shown: Show | None = None
    extra: dict[str, int] = field(default_factory=dict)


class SignalManager:
    def __init__(
        self, world: Any, cfg: SignalConfig, states: tuple[Any, Any] | None = None
    ) -> None:
        if states is None:
            import carla

            states = (carla.TrafficLightState.Green, carla.TrafficLightState.Red)
        self._green, self._red = states
        self._cfg = cfg
        self._plan = SignalPlan(cfg)
        self._groups: dict[int, _Group] = {}
        self._stops: dict[int, list[StopPoint]] = {}
        self._managed_ids: set[int] = set()  # every light of every group being managed
        lights = list(world.get_actors().filter("traffic.traffic_light*"))
        self._lights = {a.id: a for a in lights}
        self._xy = {a.id: (a.get_location().x, a.get_location().y) for a in lights}
        self.red_met = 0
        self.green_met = 0
        log.info("signals: %d traffic lights on the map", len(lights))

    def _stops_of(self, light: Any) -> list[StopPoint]:
        if light.id not in self._stops:
            self._stops[light.id] = [
                StopPoint(w.transform.location.x, w.transform.location.y, w.transform.rotation.yaw)
                for w in light.get_stop_waypoints()
            ]
        return self._stops[light.id]

    def _matching(self, light: Any, view: DriverView) -> list[tuple[StopPoint, float]]:
        out = []
        for stop in self._stops_of(light):
            ahead = distance_ahead_m(view.x, view.y, view.yaw_deg, stop, self._cfg)
            if ahead is not None:
                out.append((stop, ahead))
        return out

    def step(self, view: DriverView, speed_mps: float, now_s: float) -> None:
        cfg = self._cfg
        reach = cfg.decide_distance_m + cfg.lateral_tolerance_m + 30.0  # pole to stop line slack
        for light_id, (x, y) in self._xy.items():
            if view.distance((x, y)) > reach or light_id in self._managed_ids:
                continue
            hits = [a for _, a in self._matching(self._lights[light_id], view) if 0 < a]
            if hits and min(hits) <= cfg.decide_distance_m:
                self._pick(self._lights[light_id], view, now_s)
        for key in list(self._groups):
            self._update(self._groups[key], view, speed_mps, now_s)

    def _pick(self, light: Any, view: DriverView, now_s: float) -> None:
        members = [light] + [m for m in light.get_group_traffic_lights() if m.id != light.id]
        mine, others, stops = [], [], []
        for m in members:
            hits = self._matching(m, view)
            if hits:
                mine.append(m)
                stops.extend(s for s, _ in hits)
            else:
                others.append(m)
        green = self._plan.next_is_green()
        if green:
            self.green_met += 1
        else:
            self.red_met += 1
        group = _Group(light.id, mine, others, stops, ManagedLight(self._cfg, green, now_s))
        for m in members:
            m.freeze(True)
            self._managed_ids.add(m.id)
        self._groups[light.id] = group
        self._show(group, Show.GREEN if green else Show.RED)

    def _update(self, g: _Group, view: DriverView, speed_mps: float, now_s: float) -> None:
        aheads = [
            a
            for s in g.stops
            if (a := distance_ahead_m(view.x, view.y, view.yaw_deg, s, self._cfg)) is not None
        ]
        if not aheads:  # driver turned off or left the lane: nothing more to manage here
            self._release(g)
            return
        cmd = g.managed.update(now_s, min(aheads, key=abs), speed_mps)
        if cmd.release:
            self._release(g)
        else:
            self._show(g, cmd.show)

    def _show(self, g: _Group, show: Show) -> None:
        if g.shown is show:
            return
        g.shown = show
        mine, other = (self._green, self._red) if show is Show.GREEN else (self._red, self._green)
        for m in g.mine:
            m.set_state(mine)
        for m in g.others:
            m.set_state(other)

    def _release(self, g: _Group) -> None:
        for m in g.mine + g.others:
            self._managed_ids.discard(m.id)
            try:
                m.freeze(False)
            except RuntimeError:  # light already gone
                pass
        del self._groups[g.key]

    def release_all(self) -> None:
        for g in list(self._groups.values()):
            self._release(g)
