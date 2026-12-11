"""Driver input from the Logitech G923 or the keyboard (for testing without the wheel).

Both devices offer the same things: poll() -> ControlInput (incl. a gear shift from
the paddles or Q/E), pause_requested (Esc) and quit_requested (closing the window).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import ControlsConfig  # noqa: E402
from .mapping import ControlInput, UntouchedPedals, step_towards, wheel_input  # noqa: E402

log = logging.getLogger(__name__)


class InputDevice(Protocol):
    quit_requested: bool  # window closed
    pause_requested: bool  # Esc

    def open(self) -> None: ...

    def poll(self, dt_s: float) -> ControlInput: ...

    def close(self) -> None: ...


def _handle_window_events(device: InputDevice, cfg: ControlsConfig) -> int:
    """Window, Esc and gear-shift events. Returns this frame's shift (+1, -1 or 0):
    paddles on the wheel, E (up) / Q (down) on the keyboard."""
    shift = 0
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            device.quit_requested = True
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                device.pause_requested = True
            elif event.key == pygame.K_e:
                shift = 1
            elif event.key == pygame.K_q:
                shift = -1
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == cfg.shift_up_button:
                shift = 1
            elif event.button == cfg.shift_down_button:
                shift = -1
            else:
                log.debug("wheel button %d pressed (not used)", event.button)
    return shift


class KeyboardControls:
    """W/Up = throttle, S/Down = brake, A/D or Left/Right = steer, E/Q = gear up/down,
    Esc = pause."""

    def __init__(self, cfg: ControlsConfig) -> None:
        self.cfg = cfg
        self.quit_requested = False
        self.pause_requested = False
        self._steer = 0.0

    def open(self) -> None:
        pygame.init()

    def poll(self, dt_s: float) -> ControlInput:
        shift = _handle_window_events(self, self.cfg)
        keys = pygame.key.get_pressed()
        left = keys[pygame.K_a] or keys[pygame.K_LEFT]
        right = keys[pygame.K_d] or keys[pygame.K_RIGHT]
        target = (1.0 if right else 0.0) - (1.0 if left else 0.0)
        self._steer = step_towards(self._steer, target, self.cfg.keyboard_steer_rate_per_s * dt_s)
        throttle = 1.0 if (keys[pygame.K_w] or keys[pygame.K_UP]) else 0.0
        brake = 1.0 if (keys[pygame.K_s] or keys[pygame.K_DOWN]) else 0.0
        return ControlInput(steer=self._steer, throttle=throttle, brake=brake, shift=shift)

    def close(self) -> None:
        pass


class WheelControls:
    """Logitech G923 (or any wheel) read through pygame's joystick support."""

    def __init__(self, cfg: ControlsConfig) -> None:
        self.cfg = cfg
        self.quit_requested = False
        self.pause_requested = False
        self._joystick: pygame.joystick.JoystickType | None = None
        self._axis: Callable[[int], float] = lambda axis: 0.0

    def open(self) -> None:
        pygame.init()
        pygame.joystick.init()
        count = pygame.joystick.get_count()
        if count == 0:
            raise RuntimeError("no wheel found: is G HUB running and the G923 in PC mode?")
        sticks = [pygame.joystick.Joystick(i) for i in range(count)]
        chosen = next((j for j in sticks if "G923" in j.get_name()), sticks[0])
        chosen.init()
        needed = max(self.cfg.steer_axis, self.cfg.throttle_axis, self.cfg.brake_axis)
        if chosen.get_numaxes() <= needed:
            raise RuntimeError(
                f"{chosen.get_name()} has {chosen.get_numaxes()} axes but settings use axis "
                f"{needed}; run tools/calibrate_wheel.py"
            )
        log.info("using wheel: %s", chosen.get_name())
        self._joystick = chosen
        self._axis = UntouchedPedals(chosen.get_axis, self.cfg)

    def poll(self, dt_s: float) -> ControlInput:
        shift = _handle_window_events(self, self.cfg)
        assert self._joystick is not None, "open() first"
        return replace(wheel_input(self._axis, self.cfg), shift=shift)

    def close(self) -> None:
        if self._joystick is not None:
            self._joystick.quit()
            self._joystick = None


def make_input_device(cfg: ControlsConfig) -> InputDevice:
    return WheelControls(cfg) if cfg.device == "g923" else KeyboardControls(cfg)
