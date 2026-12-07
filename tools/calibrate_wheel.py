"""Step-by-step G923 calibration. Writes the measured values into config/session.yaml.

    python tools/calibrate_wheel.py

Each step shows one instruction. Get into position, then press Enter (keyboard) or any
button on the wheel to record it; nothing moves on by itself. At the end a live test
screen shows exactly what the car will get; Enter saves, R starts again, Esc quits
without saving.

Before starting, in Logitech G HUB set: Operating Range = wheel_range_deg in
session.yaml (900), Sensitivity 50, Centering Spring on.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

from shocksim.config import (  # noqa: E402
    DEFAULT_CONFIG_DIR,
    ControlsConfig,
    load_config,
    set_yaml_values,
)
from shocksim.devices.mapping import largest_change, wheel_input  # noqa: E402

SCREEN_PX = (1280, 720)
MIN_MOVE = 0.3  # an axis must change at least this much (of its -1..1 range) to count
HOLD = "Hold it there and press a wheel button (or Enter)."
RELEASED = "Foot off, then press a wheel button."
STEPS = [
    ("left", "Turn the wheel all the way LEFT until it stops", HOLD),
    ("right", "Turn the wheel all the way RIGHT until it stops", HOLD),
    ("center", "Put the wheel straight and let go", "Hands off, feet off, then press Enter."),
    ("gas_down", "Press the GAS pedal fully down", HOLD),
    ("gas_up", "Release the GAS pedal", RELEASED),
    (
        "brake_down",
        "Press the BRAKE as hard as for an EMERGENCY STOP",
        HOLD + "\nThis press will count as 100% brake.",
    ),
    ("brake_up", "Release the BRAKE pedal", RELEASED),
]

BG = (15, 18, 35)
YELLOW = (255, 225, 90)
GREY = (190, 190, 200)
GREEN = (90, 220, 120)
RED = (240, 90, 90)


class Ui:
    def __init__(self, js: pygame.joystick.JoystickType) -> None:
        self.js = js
        self.screen = pygame.display.set_mode(SCREEN_PX)
        pygame.display.set_caption("G923 calibration")
        self.big = pygame.font.SysFont("arial", 44, bold=True)
        self.mid = pygame.font.SysFont("arial", 30)
        self.small = pygame.font.SysFont("consolas", 22)
        self.clock = pygame.time.Clock()

    def axes(self) -> list[float]:
        return [self.js.get_axis(i) for i in range(self.js.get_numaxes())]

    def text(self, s: str, font: pygame.font.Font, color, y: int, x: int = 60) -> int:
        for line in s.split("\n"):
            self.screen.blit(font.render(line, True, color), (x, y))
            y += font.get_linesize() + 4
        return y

    def raw_axes_panel(self, y: int) -> None:
        for i, v in enumerate(self.axes()):
            pygame.draw.rect(self.screen, (60, 60, 80), (60, y, 400, 18))
            pygame.draw.rect(self.screen, GREY, (60 + int((v + 1) * 200) - 3, y, 6, 18))
            self.screen.blit(self.small.render(f"axis {i}: {v:+.3f}", True, GREY), (480, y - 3))
            y += 30

    def wait_key(self) -> str:
        """Next action: 'ok' (Enter / Space / any wheel button), 'redo' (R) or 'quit' (Esc)."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return "quit"
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return "quit"
                if event.key == pygame.K_r:
                    return "redo"
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    return "ok"
            if event.type == pygame.JOYBUTTONDOWN:
                return "ok"
        return ""

    def step(self, n: int, title: str, detail: str) -> list[float] | None:
        while True:
            action = self.wait_key()
            if action == "quit":
                return None
            if action == "ok":
                return self.axes()
            self.screen.fill(BG)
            self.text(f"Step {n} of {len(STEPS)}", self.mid, GREY, 50)
            self.text(title, self.big, YELLOW, 120)
            self.text(detail, self.mid, GREY, 200)
            self.raw_axes_panel(340)
            self.text("Esc = quit without saving", self.small, GREY, 660)
            pygame.display.flip()
            self.clock.tick(60)

    def message(self, title: str, detail: str, color=YELLOW) -> str:
        """Show a message until Enter / wheel button (ok), R (redo) or Esc (quit)."""
        while True:
            action = self.wait_key()
            if action:
                return action
            self.screen.fill(BG)
            self.text(title, self.big, color, 120)
            self.text(detail, self.mid, GREY, 220)
            pygame.display.flip()
            self.clock.tick(30)

    def live_test(self, c: ControlsConfig, max_steer_deg: float) -> str:
        """Show what the car will get. Returns 'ok' (save), 'redo' or 'quit'."""
        half_range = c.wheel_range_deg / 2
        while True:
            # wheel buttons are needed for steering tests here, so only the keyboard decides
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return "quit"
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return "quit"
                    if event.key == pygame.K_r:
                        return "redo"
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        return "ok"
            m = wheel_input(self.js.get_axis, c)
            self.screen.fill(BG)
            self.text("Test: drive the wheel and pedals", self.big, YELLOW, 40)
            self.text(
                "Check: wheel straight = 0, full lock = 100% each way,\n"
                "gas and brake 0% when released and 100% when fully pressed.",
                self.mid,
                GREY,
                110,
            )
            wheel_deg = m.steer * half_range
            road_deg = m.steer * max_steer_deg
            y = 230
            y = self.text(
                f"Steering  {100 * m.steer:+5.0f}%   wheel {wheel_deg:+5.0f} deg   "
                f"road wheels {road_deg:+5.1f} deg",
                self.mid,
                GREY,
                y,
            )
            self.bar(y + 4, m.steer, centred=True)
            y += 60
            y = self.text(f"Gas     {100 * m.throttle:5.0f}%", self.mid, GREY, y)
            self.bar(y + 4, m.throttle, color=GREEN)
            y += 60
            y = self.text(f"Brake   {100 * m.brake:5.0f}%", self.mid, GREY, y)
            self.bar(y + 4, m.brake, color=RED)
            self.draw_wheel((1060, 330), 120, wheel_deg)
            self.text(
                "Enter = save to config/session.yaml    R = start again    Esc = quit, no save",
                self.small,
                YELLOW,
                660,
            )
            pygame.display.flip()
            self.clock.tick(60)

    def bar(self, y: int, value: float, centred: bool = False, color=YELLOW) -> None:
        x, w, h = 60, 800, 24
        pygame.draw.rect(self.screen, (60, 60, 80), (x, y, w, h))
        if centred:
            mid = x + w // 2
            end = mid + int(value * w / 2)
            pygame.draw.rect(self.screen, color, (min(mid, end), y, abs(end - mid), h))
            pygame.draw.line(self.screen, GREY, (mid, y - 4), (mid, y + h + 4), 2)
        else:
            pygame.draw.rect(self.screen, color, (x, y, int(value * w), h))

    def draw_wheel(self, centre: tuple[int, int], r: int, angle_deg: float) -> None:
        """A simple steering wheel that turns with the real one (12 o'clock mark on top)."""
        cx, cy = centre
        pygame.draw.circle(self.screen, GREY, centre, r, 14)
        for spoke_deg in (90, 210, 330):
            a = math.radians(spoke_deg + angle_deg)
            end = (cx + r * math.cos(a), cy + r * math.sin(a))
            pygame.draw.line(self.screen, GREY, centre, end, 12)
        a = math.radians(-90 + angle_deg)
        pygame.draw.circle(self.screen, YELLOW, (cx + r * math.cos(a), cy + r * math.sin(a)), 10)


def calibrate(ui: Ui, base: ControlsConfig) -> ControlsConfig | None | str:
    """Run the steps once. Returns new settings, None (quit) or an error message to show."""
    shots: dict[str, list[float]] = {}
    for n, (key, title, detail) in enumerate(STEPS, start=1):
        axes = ui.step(n, title, detail)
        if axes is None:
            return None
        shots[key] = axes

    steer = largest_change(shots["left"], shots["right"])
    gas = largest_change(shots["gas_up"], shots["gas_down"], exclude=(steer,))
    brake = largest_change(shots["brake_up"], shots["brake_down"], exclude=(steer, gas))
    moves = {
        "Steering (left vs right)": abs(shots["right"][steer] - shots["left"][steer]),
        "Gas pedal": abs(shots["gas_down"][gas] - shots["gas_up"][gas]),
        "Brake pedal": abs(shots["brake_down"][brake] - shots["brake_up"][brake]),
    }
    too_small = [name for name, d in moves.items() if d < MIN_MOVE]
    if too_small:
        return "No movement seen for: " + ", ".join(too_small)
    center = shots["center"][steer]
    left, right = shots["left"][steer], shots["right"][steer]
    if not (min(left, right) < center < max(left, right)):
        return "Centre is not between full left and full right. Was the wheel straight?"
    return replace(
        base,
        steer_axis=steer,
        throttle_axis=gas,
        brake_axis=brake,
        steer_center_value=round(center, 4),
        steer_left_value=round(left, 4),
        steer_right_value=round(right, 4),
        throttle_released_value=round(shots["gas_up"][gas], 4),
        throttle_pressed_value=round(shots["gas_down"][gas], 4),
        brake_released_value=round(shots["brake_up"][brake], 4),
        brake_pressed_value=round(shots["brake_down"][brake], 4),
    )


SAVED_KEYS = (
    "steer_axis",
    "throttle_axis",
    "brake_axis",
    "steer_center_value",
    "steer_left_value",
    "steer_right_value",
    "throttle_released_value",
    "throttle_pressed_value",
    "brake_released_value",
    "brake_pressed_value",
)


def save(c: ControlsConfig) -> Path:
    path = DEFAULT_CONFIG_DIR / "session.yaml"
    values = {k: getattr(c, k) for k in SAVED_KEYS}
    path.write_text(
        set_yaml_values(path.read_text(encoding="utf-8"), "controls", values), encoding="utf-8"
    )
    load_config()  # fails loudly if the saved file is not valid
    return path


def main() -> int:
    cfg = load_config().session
    pygame.init()
    pygame.joystick.init()
    if pygame.joystick.get_count() == 0:
        print("No wheel found. Is G HUB running and the G923 in PC mode?")
        return 1
    sticks = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    js = next((j for j in sticks if "G923" in j.get_name()), sticks[0])
    js.init()
    ui = Ui(js)
    intro = (
        f"Wheel: {js.get_name()}\n\n"
        "First, in Logitech G HUB set:\n"
        f"   Operating Range {cfg.controls.wheel_range_deg:.0f}, Sensitivity 50,\n"
        "   Centering Spring on\n\n"
        "Then press Enter or any wheel button to begin."
    )
    if ui.message("G923 calibration", intro) == "quit":
        return 1
    while True:
        result = calibrate(ui, cfg.controls)
        if result is None:
            print("Calibration cancelled; nothing saved.")
            return 1
        if isinstance(result, str):
            action = ui.message(
                "Something was not right", result + "\n\nPress Enter to try again.", RED
            )
            if action == "quit":
                return 1
            continue
        action = ui.live_test(result, cfg.ego.max_steer_angle_deg)
        if action == "quit":
            print("Calibration cancelled; nothing saved.")
            return 1
        if action == "ok":
            path = save(result)
            print(f"Saved to {path}:")
            for k in SAVED_KEYS:
                print(f"  {k}: {getattr(result, k)}")
            pygame.quit()
            return 0


if __name__ == "__main__":
    sys.exit(main())
