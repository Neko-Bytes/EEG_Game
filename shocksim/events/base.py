"""The lifecycle every shock event shares.

    IDLE --arm()--> ARMED --should_trigger()--> ACTIVE --update() is True--> DONE
      \\                \\                          \\
       `---------------------- abort() / timeout ----------------------> SKIPPED or DONE

The base class owns the state machine, the markers (<TYPE>_ARMED, _ONSET,
_END, _SKIPPED), the timeout and the cleanup. A subclass only writes the
four hooks: on_arm, should_trigger, on_onset, on_update. Actors created in
the hooks are passed to self.track() so they are always destroyed.
"""

from __future__ import annotations

import dataclasses
import enum
import logging
from dataclasses import dataclass
from typing import Any, ClassVar, Generic, Protocol, TypeVar

from ..core import markers
from ..core.context import LoopContext

log = logging.getLogger(__name__)


class EventState(enum.Enum):
    IDLE = "idle"
    ARMED = "armed"
    ACTIVE = "active"
    DONE = "done"
    SKIPPED = "skipped"


class ActorCleaner(Protocol):
    """The one thing the base class needs from the world: destroying actors."""

    def destroy(self, actor: Any) -> None: ...


@dataclass(frozen=True)
class BaseParams:
    """Every event's Params dataclass must include timeout_s."""

    timeout_s: float

    def validate(self) -> None:
        if self.timeout_s <= 0:
            from ..core.typed import ConfigError

            raise ConfigError("timeout_s: must be positive")


P = TypeVar("P", bound=BaseParams)


class ShockEvent(Generic[P]):
    """Base class for all shock events. See the module docstring for the lifecycle."""

    #: registered name, set by @register
    event_type: ClassVar[str] = ""
    #: the Params dataclass for this event, set by the subclass
    Params: ClassVar[type[BaseParams]] = BaseParams

    def __init__(self, params: P, world: ActorCleaner, slot_id: str = "") -> None:
        if not self.event_type:
            raise TypeError(f"{type(self).__name__} is not registered (use @register)")
        self.params: P = params
        self.world = world
        self.slot_id = slot_id
        self.state = EventState.IDLE
        self.onset_frame: int | None = None
        self.onset_time_s: float | None = None
        self._actors: list[Any] = []
        self.env: Any = None  # events/common.py:Env, set by the event system before arm()
        self.armed_at_s = 0.0
        self.min_onset_kmh = 0.0  # no onset while the driver is slower (not a fair hazard)

    # ----- hooks for subclasses -------------------------------------------------
    def on_arm(self, ctx: LoopContext) -> None:
        """Spawn hidden actors and get them into position."""

    def should_trigger(self, ctx: LoopContext) -> bool:
        """Return True on the frame the hazard should start."""
        raise NotImplementedError

    def on_onset(self, ctx: LoopContext) -> None:
        """Start the hazard (runs in the onset frame, right before the ONSET marker)."""

    def on_update(self, ctx: LoopContext) -> bool:
        """Advance the hazard each frame. Return True when it is over."""
        return True

    def onset_info(self, ctx: LoopContext) -> dict[str, Any]:
        """Extra values logged with the ONSET marker (speed, distance...)."""
        return {}

    # ----- helpers --------------------------------------------------------------
    def track(self, actor: Any) -> Any:
        """Register an actor so it is destroyed when the event ends."""
        self._actors.append(actor)
        return actor

    def _fast_enough(self) -> bool:
        if self.min_onset_kmh <= 0 or self.env is None:
            return True
        v = self.env.ego.get_velocity()
        return bool(3.6 * (v.x * v.x + v.y * v.y) ** 0.5 >= self.min_onset_kmh)

    def marker(self, stage: str) -> str:
        return markers.event_marker(self.event_type, stage)

    @property
    def finished(self) -> bool:
        return self.state in (EventState.DONE, EventState.SKIPPED)

    # ----- lifecycle driven by the event system ---------------------------------
    def arm(self, ctx: LoopContext) -> None:
        if self.state is not EventState.IDLE:
            raise RuntimeError(f"{self.event_type}: arm() called in state {self.state.value}")
        self.armed_at_s = ctx.clock.sim_time_s
        try:
            self.on_arm(ctx)
        except Exception as exc:
            log.exception("%s failed to arm", self.event_type)
            self.abort(ctx, f"arm failed: {exc}")
            return
        self.state = EventState.ARMED
        ctx.emit(self.marker(markers.STAGE_ARMED), slot=self.slot_id)

    def tick(self, ctx: LoopContext) -> None:
        if self.state is EventState.ARMED:
            if self.should_trigger(ctx) and self._fast_enough():
                self.on_onset(ctx)
                self.state = EventState.ACTIVE
                self.onset_frame = ctx.clock.frame
                self.onset_time_s = ctx.clock.sim_time_s
                ctx.begin_event(self.event_type)
                ctx.emit(
                    self.marker(markers.STAGE_ONSET), slot=self.slot_id, **self.onset_info(ctx)
                )
        elif self.state is EventState.ACTIVE:
            assert self.onset_time_s is not None
            timed_out = ctx.clock.sim_time_s - self.onset_time_s >= self.params.timeout_s
            if self.on_update(ctx) or timed_out:
                self._cleanup()
                self.state = EventState.DONE
                ctx.end_event()
                ctx.emit(self.marker(markers.STAGE_END), slot=self.slot_id, timed_out=timed_out)

    def abort(self, ctx: LoopContext, reason: str) -> None:
        """Stop the event early (missed slot, too close to the last event, error)."""
        if self.finished:
            return
        was_active = self.state is EventState.ACTIVE
        self._cleanup()
        if was_active:
            self.state = EventState.DONE
            ctx.end_event()
            ctx.emit(self.marker(markers.STAGE_END), slot=self.slot_id, aborted=reason)
        else:
            self.state = EventState.SKIPPED
            ctx.emit(self.marker(markers.STAGE_SKIPPED), slot=self.slot_id, reason=reason)

    def _cleanup(self) -> None:
        while self._actors:
            actor = self._actors.pop()
            try:
                self.world.destroy(actor)
            except Exception:
                log.exception("%s: could not destroy %r", self.event_type, actor)


def params_fields(cls: type[BaseParams]) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]
