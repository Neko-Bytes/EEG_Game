"""Tracks every actor this program spawns, so all of them can be removed at the end."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)


class ActorRegistry:
    """Remembers spawned actors and destroys them (in one batch) on cleanup.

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
        if not self._actors:
            return
        import carla

        # sensors must stop before they are destroyed
        for actor in self._actors.values():
            if hasattr(actor, "stop") and getattr(actor, "is_listening", False):
                try:
                    actor.stop()
                except RuntimeError:
                    pass
        commands = [carla.command.DestroyActor(a.id) for a in self._actors.values()]
        results = self._client.apply_batch_sync(commands, False)
        failed = [r.error for r in results if r.error]
        if failed:
            log.warning("%d actor(s) could not be destroyed: %s", len(failed), failed[:3])
        self._actors.clear()
