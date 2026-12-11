"""The game menu's Settings screen as plain data: one row per choice, changed with
left/right. Drawing it is devices/menu.py's job."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from ..config import GameConfig, PlayerSettings

RECOMMENDED = "recommended"
FPS_WARNING = "more than measured smooth: may drop below 30 fps"


@dataclass(frozen=True)
class Row:
    label: str
    value: str
    note: str  # "", RECOMMENDED or FPS_WARNING


@dataclass(frozen=True)
class _Count:
    field: str
    label: str
    step: int
    top: int
    smooth: int


class SettingsModel:
    """Rows of the Settings screen for one PlayerSettings; change() returns new settings."""

    def __init__(self, game: GameConfig, places: list[str]) -> None:
        self.places = places
        self.weathers = game.weather_choices
        self._counts = [
            _Count("vehicles", "Cars", game.vehicles_step, game.vehicles_max, game.smooth_vehicles),
            _Count("cyclists", "Bikes", 1, game.cyclists_max, game.smooth_cyclists),
            _Count("walkers", "People", game.walkers_step, game.walkers_max, game.smooth_walkers),
        ]

    def rows(self, p: PlayerSettings) -> list[Row]:
        rows = [Row("Start in", p.start_place, ""), Row("Weather", p.weather, "")]
        for c in self._counts:
            n = getattr(p, c.field)
            note = FPS_WARNING if n > c.smooth else RECOMMENDED if n == c.smooth else ""
            rows.append(Row(c.label, str(n), note))
        return rows

    def change(self, p: PlayerSettings, row: int, direction: int) -> PlayerSettings:
        """direction -1 or +1. Lists wrap around; counts stop at 0 and their maximum."""
        if row == 0:
            return dataclasses.replace(p, start_place=_cycle(self.places, p.start_place, direction))
        if row == 1:
            return dataclasses.replace(p, weather=_cycle(self.weathers, p.weather, direction))
        c = self._counts[row - 2]
        n = min(c.top, max(0, getattr(p, c.field) + direction * c.step))
        return dataclasses.replace(p, **{c.field: n})


def _cycle(options: list[str], current: str, direction: int) -> str:
    i = options.index(current) if current in options else -direction
    return options[(i + direction) % len(options)]
