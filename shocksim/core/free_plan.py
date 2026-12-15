"""When the next accident event fires in free drive, and which one. Pure logic.

Normal mode: the first event `first_s` after the start, then one every gap_min_s..gap_max_s
after the previous one ENDED (so two are never close together), never the same type twice in
a row, all types used about equally (a shuffled bag). Test mode uses shorter times.
"""

from __future__ import annotations

import random

from ..config import FreeEventsConfig


class FreePlan:
    def __init__(self, cfg: FreeEventsConfig) -> None:
        self._cfg = cfg
        self._rng = random.Random(cfg.seed)
        test = cfg.mode == "test"
        self._first = cfg.test_first_s if test else cfg.first_s
        self._gap = (
            (cfg.test_gap_min_s, cfg.test_gap_max_s) if test else (cfg.gap_min_s, cfg.gap_max_s)
        )
        self.enabled = cfg.allowed and cfg.mode != "off" and bool(cfg.types)  # never on the big map
        self.due_s = self._first
        self.last = ""
        self._bag: list[str] = []

    def due(self, now_s: float) -> bool:
        return self.enabled and now_s >= self.due_s

    def pick(self) -> str:
        """Next type: from a shuffled bag; never the type that just ran."""
        if not self._bag:
            self._bag = list(self._cfg.types)
            self._rng.shuffle(self._bag)
        for i, name in enumerate(self._bag):
            if name != self.last or len(self._cfg.types) == 1:
                return self._bag.pop(i)
        self._bag = []  # only the last type was left: start a new bag
        return self.pick()

    def postpone(self, now_s: float) -> None:
        """Not a fair moment (or the event could not be set up): look again soon."""
        self.due_s = now_s + self._cfg.retry_s

    def finished(self, now_s: float, event_type: str) -> None:
        self.last = event_type
        self.due_s = now_s + self._rng.uniform(*self._gap)

    def fair(self, speed_kmh: float, road_clear: bool) -> bool:
        c = self._cfg
        return road_clear and c.min_speed_kmh <= speed_kmh <= c.max_speed_kmh
