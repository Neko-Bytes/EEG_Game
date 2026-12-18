"""What the launcher window offers, as plain data: tabs of controls (drop-downs, sliders,
switches) for the player's settings, with the recommended value, warnings and tooltips.
Drawing it is devices/launcher.py's job; this file decides what it means.

Each map has its own recommended start place and traffic (session.yaml `maps`), so
picking another map resets those to the new map's values and keeps everything else.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from typing import Any

from ..config import AppConfig, PlayerSettings, brake_full_at
from .sound_pack import SYNTH, recorded_packs

OK, WARN = "ok", "warn"
# settings that belong to a map: they reset to the map's recommended values on a map change
MAP_FIELDS = ("start_place", "vehicles", "cyclists", "walkers", "standing_people")
TRAFFIC_FIELDS = ("vehicles", "cyclists", "walkers", "standing_people")


@dataclass(frozen=True)
class Choice:
    """A drop-down list: options are (value, text shown)."""

    key: str
    label: str
    options: list[tuple[str, str]]
    tooltip: str


@dataclass(frozen=True)
class Slider:
    key: str
    label: str
    low: int
    high: int
    step: int
    tooltip: str


@dataclass(frozen=True)
class Toggle:
    key: str
    label: str
    tooltip: str


Control = Choice | Slider | Toggle


def nice_name(preset: str) -> str:
    """'SoftRainNoon' -> 'Soft rain, noon'; 'old town' stays 'Old town'."""
    words = re.findall(r"[A-Z][a-z]*|[a-z]+", preset)
    if len(words) >= 2 and words[-1] in ("Noon", "Sunset", "Night", "Morning"):
        return " ".join(words[:-1]).capitalize() + ", " + words[-1].lower()
    return preset[:1].upper() + preset[1:] if preset else preset


class LauncherModel:
    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    def _game(self, p: PlayerSettings) -> Any:
        return self.cfg.with_map(p.map).session.game

    def recommended(self, p: PlayerSettings) -> PlayerSettings:
        """p with the map's recommended start place and traffic."""
        base = PlayerSettings.defaults(self.cfg, p.map)
        return dataclasses.replace(p, **{f: getattr(base, f) for f in MAP_FIELDS})

    def change(self, p: PlayerSettings, key: str, value: Any) -> PlayerSettings:
        """p with one setting changed; a new map brings its own start place and traffic."""
        if key == "map":
            if value == p.map:
                return p
            return self.recommended(dataclasses.replace(p, map=value))
        return dataclasses.replace(p, **{key: value})

    def tabs(self, p: PlayerSettings) -> list[tuple[str, list[Control]]]:
        cfg = self.cfg.with_map(p.map)
        s = cfg.session
        g = s.game
        maps = [(k, m.label) for k, m in self.cfg.maps.items()]
        places = [(name, nice_name(name)) for name in s.ego.start_places_xy_m]
        weathers = [(w, nice_name(w)) for w in g.weather_choices]
        sound_packs = [(SYNTH, "Built-in (synthesised)")] + [
            (name, nice_name(name)) for name in recorded_packs()
        ]
        return [
            (
                "Drive",
                [
                    Choice("map", "Map", maps, self.cfg.maps[p.map].about),
                    Choice("start_place", "Start at", places, "Where your car starts on this map."),
                    Choice(
                        "accident_events",
                        "Accident events",
                        [
                            ("normal", "Normal (about 6 in 10 min)"),
                            ("test", "Often (every 30-45 s, for testing)"),
                            ("off", "Off"),
                        ],
                        "Sudden hazards on the road: braking cars, people running out, debris...",
                    ),
                    Choice(
                        "weather",
                        "Weather and time",
                        weathers,
                        "Night and rain look great but cost 2-5 frames per second.",
                    ),
                ],
            ),
            (
                "Traffic",
                [
                    Slider(
                        "vehicles",
                        "Cars",
                        0,
                        g.vehicles_max,
                        g.vehicles_step,
                        "Cars, vans, trucks and motorbikes driving around (they obey "
                        "lights and speed limits).",
                    ),
                    Slider("cyclists", "Bikes", 0, g.cyclists_max, 1, "Cyclists on the road."),
                    Slider(
                        "walkers",
                        "People walking",
                        0,
                        g.walkers_max,
                        g.walkers_step,
                        "Pedestrians walking on the pavements.",
                    ),
                    Slider(
                        "standing_people",
                        "People standing",
                        0,
                        g.standing_max,
                        1,
                        "People standing in small groups (talking, waiting). Cheap for "
                        "the frame rate.",
                    ),
                ],
            ),
            (
                "Car",
                [
                    Choice(
                        "device",
                        "Drive with",
                        [
                            ("g923", "Logitech G923 wheel and pedals"),
                            ("keyboard", "Keyboard (W/S speed, A/D steer, Q/E gears)"),
                        ],
                        "The wheel needs G HUB running and the G923 in PC mode.",
                    ),
                    Slider(
                        "brake_strength_pct",
                        "Brake strength",
                        0,
                        100,
                        5,
                        "Higher = full braking with a lighter press. The G923 brake gets "
                        "very stiff near the end, so full force comes earlier.",
                    ),
                ],
            ),
            (
                "Sound",
                [
                    Slider("sound_master_pct", "All sound", 0, 100, 5, "0 = silent."),
                    Slider("sound_engine_pct", "Engine", 0, 100, 5, "Rises with speed and pedal."),
                    Slider(
                        "sound_road_pct",
                        "Road and wind",
                        0,
                        100,
                        5,
                        "Tyre rumble on the road and wind, louder the faster you go.",
                    ),
                    Slider(
                        "sound_tyres_pct",
                        "Tyre screech",
                        0,
                        100,
                        5,
                        "On hard braking and fast cornering.",
                    ),
                    Slider(
                        "sound_ambience_pct",
                        "City ambience",
                        0,
                        100,
                        5,
                        "Distant traffic hum of the city.",
                    ),
                    Slider(
                        "sound_traffic_pct",
                        "Cars around you",
                        0,
                        100,
                        5,
                        "The engines and tyres of the other cars, louder when they are close.",
                    ),
                    Choice(
                        "sound_pack",
                        "Sound set",
                        sound_packs,
                        "Recorded car sounds (assets/sounds) or the built-in synthesised ones.",
                    ),
                ],
            ),
            (
                "Screen",
                [
                    Toggle(
                        "fullscreen",
                        "Full screen",
                        "Off: the drive opens in a window (for testing).",
                    ),
                    Toggle(
                        "show_speed", "Show speed and gear", "Speed and R / N / D at the bottom."
                    ),
                ],
            ),
        ]

    def _allowed_events(self, p: PlayerSettings) -> bool:
        return self.cfg.with_map(p.map).session.free_events.allowed

    def note(self, p: PlayerSettings, key: str) -> tuple[str, str]:
        """(text, OK or WARN) shown next to a setting; ("", OK) when nothing to say."""
        g = self._game(p)
        if key in TRAFFIC_FIELDS:
            value = getattr(p, key)
            smooth = getattr(g, f"smooth_{'standing' if key == 'standing_people' else key}")
            if value > smooth:
                return f"Above the recommended {smooth}: may drop below 30 fps", WARN
            if value == smooth:
                return "Recommended", OK
            return f"Recommended: {smooth}", OK
        if key == "accident_events" and not self._allowed_events(p):
            return "Not used on this map (it stays free of accidents)", OK
        if key == "weather" and p.weather in g.slow_weathers:
            return "Costs 2-5 fps", WARN
        if key == "brake_strength_pct":
            full = round(brake_full_at(p.brake_strength_pct) * 100)
            base = PlayerSettings.defaults(self.cfg, p.map).brake_strength_pct
            tail = " (recommended)" if p.brake_strength_pct == base else ""
            return f"Full brake at {full}% of the pedal travel{tail}", OK
        if (
            key == "start_place"
            and p.start_place == PlayerSettings.defaults(self.cfg, p.map).start_place
        ):
            return "Recommended", OK
        return "", OK

    def problems(self, p: PlayerSettings) -> list[str]:
        """Warnings to repeat next to the Start button."""
        tabs = self.tabs(p)
        keys = [c.key for _, controls in tabs for c in controls]
        return [text for k in keys for text, level in [self.note(p, k)] if level == WARN]
