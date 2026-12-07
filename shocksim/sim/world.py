"""Tracks every actor this program spawns, so all of them can be removed at the end."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

WALKER_AI = "controller.ai.walker"


def is_walker_ai(actor: Any) -> bool:
    return getattr(actor, "type_id", "") == WALKER_AI


def split_walker_ais(actors: Any) -> tuple[list[Any], list[Any]]:
    """(pedestrian AI controllers, everything else): the AIs must go first."""
    actors = list(actors)
    return [a for a in actors if is_walker_ai(a)], [a for a in actors if not is_walker_ai(a)]


class ActorRegistry:
    """Remembers spawned actors and destroys them all on cleanup.

    Implements the ActorCleaner protocol used by events/base.py.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self._actors: dict[int, Any] = {}

    def __len__(self) -> int:
        return len(self._actors)

    def add(self, actor: Any) -> Any:
        self._actors[actor.id] = actor
        return actor

    def destroy(self, actor: Any) -> None:
        self._actors.pop(actor.id, None)
        if getattr(actor, "is_alive", True):
            actor.destroy()

    def destroy_all(self) -> None:
        """Remove everything, in the order CARLA needs (measured 2026-12-07: one mixed
        batch gave 'not found' errors for 9 actors):

        1. stop sensors and pedestrian AIs, one world step, destroy the AIs;
        2. one more world step, then destroy everything else.

        CARLA may still print "NAV: could not restore movement of walker N" for a few
        pedestrians afterwards; they are gone, the message is harmless.
        """
        if not self._actors:
            return
        import carla

        actors = list(self._actors.values())
        for actor in actors:
            if is_walker_ai(actor) or getattr(actor, "is_listening", False):
                try:
                    actor.stop()
                except RuntimeError:
                    pass
        first, rest = split_walker_ais(actors)
        world = self._client.get_world()
        step = world.tick if first and world.get_settings().synchronous_mode else None
        failed = []
        for group in (first, rest):
            if not group:
                continue
            if step:
                step()
            commands = [carla.command.DestroyActor(a.id) for a in group]
            results = self._client.apply_batch_sync(commands, False)
            failed += [
                f"{a.type_id}: {r.error}" for a, r in zip(group, results, strict=True) if r.error
            ]
        if failed:
            log.warning("%d actor(s) could not be destroyed: %s", len(failed), failed[:5])
        self._actors.clear()
