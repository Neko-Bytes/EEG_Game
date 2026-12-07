"""Show the G923's raw axes and buttons live, plus how the settings map them.

    python tools/wheel_test.py

Turn the wheel and press each pedal one at a time; note which axis number moves
and its value with the pedal up and fully down. Put those into config/session.yaml
(controls: steer_axis, throttle_axis, brake_axis, pedal_released_value,
pedal_pressed_value). Close the window or press Esc to quit.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from shocksim.config import load_config  # noqa: E402
from shocksim.devices.mapping import apply_deadzone, pedal_fraction  # noqa: E402


def main() -> int:
    c = load_config().session.controls
    pygame.init()
    pygame.joystick.init()
    if pygame.joystick.get_count() == 0:
        print("No wheel found. Is G HUB running and the G923 in PC mode?")
        return 1
    js = pygame.joystick.Joystick(0)
    js.init()
    screen = pygame.display.set_mode((760, 520))
    pygame.display.set_caption(f"wheel test - {js.get_name()}")
    font = pygame.font.SysFont("consolas", 20)
    clock = pygame.time.Clock()

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (
                event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
            ):
                pygame.quit()
                return 0
        lines = [f"{js.get_name()}: {js.get_numaxes()} axes, {js.get_numbuttons()} buttons", ""]
        for i in range(js.get_numaxes()):
            v = js.get_axis(i)
            bar = "#" * int((v + 1) * 15)
            role = {c.steer_axis: "steer", c.throttle_axis: "throttle", c.brake_axis: "brake"}
            lines.append(f"axis {i}: {v:+.3f} {bar:<30} {role.get(i, '')}")
        pressed = [str(b) for b in range(js.get_numbuttons()) if js.get_button(b)]
        lines += ["", "buttons down: " + (", ".join(pressed) or "none"), ""]
        steer = apply_deadzone(js.get_axis(c.steer_axis), c.steer_deadzone)
        thr = pedal_fraction(
            js.get_axis(c.throttle_axis), c.pedal_released_value, c.pedal_pressed_value
        )
        brk = pedal_fraction(
            js.get_axis(c.brake_axis), c.pedal_released_value, c.pedal_pressed_value
        )
        lines.append(f"mapped: steer {steer:+.2f}  throttle {thr:.2f}  brake {brk:.2f}")

        screen.fill((20, 20, 20))
        for n, text in enumerate(lines):
            screen.blit(font.render(text, True, (230, 230, 230)), (16, 16 + 26 * n))
        pygame.display.flip()
        clock.tick(30)


if __name__ == "__main__":
    sys.exit(main())
