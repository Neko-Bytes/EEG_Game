"""Connecting to CARLA and running it in synchronous mode, always cleaned up.

Usage:

    with carla_session(cfg.session.carla) as sim:
        ...  # sim.world, sim.client, sim.traffic_manager, sim.actors

On exit (normal end, error or Ctrl+C) every actor we spawned is destroyed and
the server goes back to normal (asynchronous) mode, so CARLA is never left
frozen waiting for ticks.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from ..config import CarlaConfig
from .world import ActorRegistry

log = logging.getLogger(__name__)


class MapNotFoundError(LookupError):
    pass


def resolve_map_name(wanted: str, available: list[str]) -> str:
    """Match a short name ("Town10HD") to the server's full path ("/Game/Carla/Maps/Town10HD_Opt").

    Exact base-name match wins; otherwise a unique prefix match. Pure function, unit-tested.
    """
    bases = {path.rsplit("/", 1)[-1]: path for path in available}
    if wanted in bases:
        return bases[wanted]
    matches = [path for base, path in bases.items() if base.lower().startswith(wanted.lower())]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise MapNotFoundError(f"map {wanted!r} not found; server has: {sorted(bases)}")
    names = sorted(m.rsplit("/", 1)[-1] for m in matches)
    raise MapNotFoundError(f"map {wanted!r} is ambiguous: {names}")


@dataclass
class CarlaHandles:
    client: Any
    world: Any
    traffic_manager: Any
    actors: ActorRegistry

    def tick(self) -> int:
        """Advance the server one fixed step. Returns CARLA's frame number."""
        return self.world.tick()


def connect(cfg: CarlaConfig) -> Any:
    import carla

    client = carla.Client(cfg.host, cfg.port)
    client.set_timeout(cfg.timeout_s)
    return client


def load_map(client: Any, wanted: str, load_timeout_s: float, normal_timeout_s: float) -> Any:
    """Load the map unless it is already loaded (loading takes a while)."""
    world = client.get_world()
    target = resolve_map_name(wanted, list(client.get_available_maps()))
    current = world.get_map().name
    if current.rsplit("/", 1)[-1] != target.rsplit("/", 1)[-1]:
        log.info("loading map %s (was %s)", target, current)
        client.set_timeout(load_timeout_s)
        try:
            world = client.load_world(target)
        finally:
            client.set_timeout(normal_timeout_s)
    return world


# Actor kinds a drive spawns. The CARLA server on this PC is ours alone, so any of these
# found at the start are leftovers from a run that was killed before its cleanup.
LEFTOVER_PATTERNS = ("sensor.*", "controller.ai.walker", "walker.*", "vehicle.*")


def clear_leftovers(client: Any, world: Any) -> int:
    """Destroy cars, people and sensors left behind by a killed run. Needs one tick
    beforehand: in sync mode the actor list is empty until the world has stepped."""
    import carla

    found = world.get_actors()
    ids = [a.id for pattern in LEFTOVER_PATTERNS for a in found.filter(pattern)]
    if ids:
        client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids], True)
        log.warning("removed %d actor(s) left over from an earlier run that was killed", len(ids))
    return len(ids)


def apply_weather(world: Any, preset: str, min_sun_altitude_deg: float = 0.0) -> None:
    """Set a named weather preset. Weather resets when a map loads, so call it after."""
    import carla

    found = getattr(carla.WeatherParameters, preset, None)
    if not isinstance(found, carla.WeatherParameters):
        names = sorted(n for n in dir(carla.WeatherParameters) if n[:1].isupper())
        raise ValueError(f"carla.weather {preset!r} is not a CARLA preset; choose from {names}")
    weather: Any = found
    if 0 < weather.sun_altitude_angle < min_sun_altitude_deg:
        weather = carla.WeatherParameters(
            **{
                n: getattr(weather, n)
                for n in dir(weather)
                if not n.startswith("_") and isinstance(getattr(weather, n), float)
            }
        )
        weather.sun_altitude_angle = min_sun_altitude_deg
    world.set_weather(weather)
    log.info("weather: %s", preset)


@contextmanager
def carla_session(cfg: CarlaConfig) -> Iterator[CarlaHandles]:
    client = connect(cfg)
    world = load_map(client, cfg.map, cfg.map_load_timeout_s, cfg.timeout_s)
    apply_weather(world, cfg.weather, cfg.min_sun_altitude_deg)
    original_settings = world.get_settings()
    traffic_manager = client.get_trafficmanager(cfg.traffic_manager_port)
    actors = ActorRegistry(client)

    try:
        settings = world.get_settings()
        settings.synchronous_mode = True
        settings.fixed_delta_seconds = cfg.fixed_delta_s
        if cfg.tile_stream_distance_m > 0:
            settings.tile_stream_distance = cfg.tile_stream_distance_m
        if cfg.actor_active_distance_m > 0:
            settings.actor_active_distance = cfg.actor_active_distance_m
        settings.max_culling_distance = cfg.max_culling_distance_m
        world.apply_settings(settings)
        traffic_manager.set_synchronous_mode(True)
        world.tick()  # apply settings before anything spawns
        if clear_leftovers(client, world):
            world.tick()
        yield CarlaHandles(client, world, traffic_manager, actors)
    finally:
        client.set_timeout(cfg.cleanup_timeout_s)  # a dead server must not hang the exit
        try:
            actors.destroy_all()
        except Exception:
            log.exception("destroying actors failed")
        try:
            traffic_manager.set_synchronous_mode(False)
            world.apply_settings(original_settings)
        except Exception:
            log.exception("restoring CARLA settings failed; restart the CARLA server")
