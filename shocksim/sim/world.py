"""Tracks every actor this program spawns, so all of them can be removed at the end."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

WALKER_AI = "controller.ai.walker"
NOT_FOUND = "not found"  # CARLA's error text for an actor that no longer exists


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
        """Remove everything in the order CARLA's walker docs ask for:

        1. stop sensors and pedestrian AIs, one world step, destroy the AIs;
        2. one more world step, then destroy everything else.

        A few pedestrians may already be gone (CARLA removes some itself, e.g. after a
        collision); that is logged as information. CARLA may also print "NAV: could
        not restore movement of walker N" for them; it is harmless.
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
        failed, gone = [], 0
        for group in (first, rest):
            if not group:
                continue
            if step:
                step()
            commands = [carla.command.DestroyActor(a.id) for a in group]
            results = self._client.apply_batch_sync(commands, False)
            for actor, result in zip(group, results, strict=True):
                if NOT_FOUND in result.error:
                    gone += 1  # CARLA removed it already, e.g. a pedestrian hit by a car
                elif result.error:
                    failed.append(f"{actor.type_id}: {result.error}")
        if gone:
            log.info("%d actor(s) were already gone at cleanup", gone)
        if failed:
            log.warning("%d actor(s) could not be destroyed: %s", len(failed), failed[:5])
        self._actors.clear()
