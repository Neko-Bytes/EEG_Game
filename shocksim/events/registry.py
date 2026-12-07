"""Event lookup by name, with parameters checked against each event's Params."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..core.typed import ConfigError, from_dict
from .base import ActorCleaner, BaseParams, ShockEvent

_REGISTRY: dict[str, type[ShockEvent]] = {}


def register(name: str) -> Callable[[type[ShockEvent]], type[ShockEvent]]:
    """Class decorator: @register("lead_brake")."""

    def deco(cls: type[ShockEvent]) -> type[ShockEvent]:
        if name in _REGISTRY and _REGISTRY[name] is not cls:
            raise ValueError(f"event {name!r} is already registered by {_REGISTRY[name]}")
        if not (isinstance(cls.Params, type) and issubclass(cls.Params, BaseParams)):
            raise TypeError(f"{cls.__name__}.Params must subclass BaseParams")
        cls.event_type = name
        _REGISTRY[name] = cls
        return cls

    return deco


def available() -> list[str]:
    return sorted(_REGISTRY)


def get(name: str) -> type[ShockEvent]:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise ConfigError(f"no event registered as {name!r}; available: {available()}") from None


def build_params(name: str, raw: dict[str, Any]) -> BaseParams:
    cls = get(name)
    return from_dict(cls.Params, raw, path=f"events.yaml: {name}")


def check_all(event_types: list[str], events_raw: dict[str, dict[str, Any]]) -> None:
    """Fail at start if any scheduled event is unregistered or has bad parameters."""
    for name in event_types:
        if name not in events_raw:
            raise ConfigError(f"events.yaml: no parameters for scheduled event {name!r}")
        build_params(name, events_raw[name])


def create(name: str, raw: dict[str, Any], world: ActorCleaner, slot_id: str = "") -> ShockEvent:
    cls = get(name)
    return cls(build_params(name, raw), world, slot_id)


def _unregister_for_tests(name: str) -> None:
    _REGISTRY.pop(name, None)
