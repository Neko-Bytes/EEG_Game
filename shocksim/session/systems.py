"""The System interface.

A system is one part of the program that runs once per frame: reading the
wheel, stepping CARLA, running events, drawing the screen, recording data.
Systems get their dependencies through their constructor (wired up in
session/runner.py), not through globals or a shared dictionary.
"""

from __future__ import annotations

from typing import Protocol

from ..core.context import LoopContext

__all__ = ["BaseSystem", "LoopContext", "System"]


class System(Protocol):
    name: str

    def setup(self, ctx: LoopContext) -> None: ...

    def tick(self, ctx: LoopContext) -> None: ...

    def teardown(self, ctx: LoopContext) -> None: ...


class BaseSystem:
    """Convenience base: override only what you need."""

    name = "system"

    def setup(self, ctx: LoopContext) -> None:
        pass

    def tick(self, ctx: LoopContext) -> None:
        pass

    def teardown(self, ctx: LoopContext) -> None:
        pass
