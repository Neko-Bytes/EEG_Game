"""The game window's menus: main menu (Play / Settings / Quit), Settings, the loading
screen and the Esc pause menu. Keyboard (arrows, Enter, Esc) or mouse. They share the
window with the drive's Display."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import TypeVar

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import DisplayConfig, PlayerSettings  # noqa: E402
from ..core.game_settings import FPS_WARNING, RECOMMENDED, Row, SettingsModel  # noqa: E402

T = TypeVar("T")

BACKGROUND = (18, 22, 30)
WHITE = (240, 240, 240)
GREY = (140, 145, 155)
HIGHLIGHT = (255, 196, 0)
GREEN = (110, 200, 120)
ORANGE = (240, 150, 60)
MENU_FPS = 30

ESC, CLOSED = -1, -2  # _choose results besides an item index
PLAY, QUIT, RESUME, TO_MENU = "play", "quit", "resume", "menu"


class GameMenu:
    def __init__(self, cfg: DisplayConfig, title: str = "EEG Drive") -> None:
        self.cfg = cfg
        self.title = title
        self.quit_requested = False  # window closed while loading
        self._clock = pygame.time.Clock()
        self._big: pygame.font.Font | None = None
        self._font: pygame.font.Font | None = None
        self._small: pygame.font.Font | None = None

    # window -----------------------------------------------------------------------------

    def open(self) -> None:
        pygame.init()
        flags = pygame.FULLSCREEN if self.cfg.fullscreen else 0
        pygame.display.set_mode((self.cfg.width_px, self.cfg.height_px), flags)
        pygame.display.set_caption(self.title)
        self._big = pygame.font.SysFont("arial", 64, bold=True)
        self._font = pygame.font.SysFont("arial", 40, bold=True)
        self._small = pygame.font.SysFont("arial", 26)

    def close(self) -> None:
        pygame.quit()

    # screens ----------------------------------------------------------------------------

    def main(self, player: PlayerSettings, model: SettingsModel) -> tuple[str, PlayerSettings]:
        """Main menu until Play or Quit. Returns the choice and the (changed) settings."""
        while True:
            hint = f"Start: {player.start_place}   Weather: {player.weather}"
            choice = self._choose(self.title, ["Play", "Settings", "Quit"], hint)
            if choice == 1:
                player = self.settings(player, model)
            else:  # Esc or closing the window quits too
                return (PLAY if choice == 0 else QUIT), player

    def settings(self, player: PlayerSettings, model: SettingsModel) -> PlayerSettings:
        """Left/right change the selected row; Esc or Back returns."""
        selected = 0
        while True:
            rows = model.rows(player)
            back = len(rows)
            rects = self._draw_settings(rows, selected, back)
            for event in self._events():
                if event.type == pygame.QUIT:
                    return player
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return player
                    if event.key in (pygame.K_UP, pygame.K_w):
                        selected = (selected - 1) % (back + 1)
                    elif event.key in (pygame.K_DOWN, pygame.K_s):
                        selected = (selected + 1) % (back + 1)
                    elif event.key in (pygame.K_LEFT, pygame.K_a) and selected < back:
                        player = model.change(player, selected, -1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_d) and selected < back:
                        player = model.change(player, selected, +1)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        if selected == back:
                            return player
                        player = model.change(player, selected, +1)
                elif event.type == pygame.MOUSEMOTION:
                    selected = _hit(rects, event.pos, selected)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
                    hit = _hit(rects, event.pos, -1)
                    if hit == back:
                        return player
                    if hit >= 0:  # left click: next value, right click: previous
                        player = model.change(player, hit, +1 if event.button == 1 else -1)

    def pause(self) -> str:
        """Esc during the drive: RESUME, TO_MENU or QUIT. Esc again resumes."""
        frozen = pygame.display.get_surface().copy()
        shade = pygame.Surface(frozen.get_size(), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 150))
        frozen.blit(shade, (0, 0))
        mouse = pygame.mouse.get_visible()
        choice = self._choose("Paused", ["Resume", "Quit to menu", "Quit game"], "", frozen)
        pygame.mouse.set_visible(mouse)
        return {ESC: RESUME, 0: RESUME, 1: TO_MENU}.get(choice, QUIT)

    def while_loading(self, work: Callable[[], T], text: str) -> T:
        """Run `work` in a background thread while the window shows a loading screen and
        stays responsive. Returns its result or re-raises its error."""
        result: list[T] = []
        error: list[BaseException] = []

        def run() -> None:
            try:
                result.append(work())
            except BaseException as exc:  # handed to the main thread below
                error.append(exc)

        worker = threading.Thread(target=run, name="loading", daemon=True)
        worker.start()
        dots = 0
        while worker.is_alive():
            for event in self._events():
                if event.type == pygame.QUIT:
                    self.quit_requested = True
            dots = (dots + 1) % (MENU_FPS * 2)
            self._draw_text_screen("Loading" + "." * (dots // (MENU_FPS // 2)), text)
        worker.join()
        if error:
            raise error[0]
        return result[0]

    def message(self, title: str, text: str) -> None:
        """Show a message until a key or click."""
        while True:
            self._draw_text_screen(title, text + "   (press any key)")
            for event in self._events():
                if event.type in (pygame.QUIT, pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                    return

    # drawing helpers --------------------------------------------------------------------

    def _events(self) -> list[pygame.event.Event]:
        self._clock.tick(MENU_FPS)
        return pygame.event.get()

    def _choose(
        self,
        title: str,
        items: list[str],
        hint: str,
        background: pygame.Surface | None = None,
    ) -> int:
        """Vertical list; returns the chosen index, ESC or CLOSED."""
        pygame.mouse.set_visible(True)
        selected = 0
        while True:
            rects = self._draw_list(title, items, selected, hint, background)
            for event in self._events():
                if event.type == pygame.QUIT:
                    return CLOSED
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return ESC
                    if event.key in (pygame.K_UP, pygame.K_w):
                        selected = (selected - 1) % len(items)
                    elif event.key in (pygame.K_DOWN, pygame.K_s):
                        selected = (selected + 1) % len(items)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                        return selected
                elif event.type == pygame.MOUSEMOTION:
                    selected = _hit(rects, event.pos, selected)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    hit = _hit(rects, event.pos, -1)
                    if hit >= 0:
                        return hit

    def _screen(self, background: pygame.Surface | None) -> pygame.Surface:
        screen = pygame.display.get_surface()
        if background is None:
            screen.fill(BACKGROUND)
        else:
            screen.blit(background, (0, 0))
        return screen

    def _centered(self, screen: pygame.Surface, font: pygame.font.Font | None, text: str,
                  color: tuple[int, int, int], y: int) -> pygame.Rect:  # fmt: skip
        assert font is not None, "open() first"
        img = font.render(text, True, color)
        rect = img.get_rect(midtop=(screen.get_width() // 2, y))
        screen.blit(img, rect)
        return rect

    def _draw_list(self, title: str, items: list[str], selected: int, hint: str,
                   background: pygame.Surface | None) -> list[pygame.Rect]:  # fmt: skip
        screen = self._screen(background)
        h = screen.get_height()
        self._centered(screen, self._big, title, WHITE, h // 5)
        rects = []
        for i, item in enumerate(items):
            color = HIGHLIGHT if i == selected else WHITE
            rect = self._centered(screen, self._font, item, color, h * 2 // 5 + i * 70)
            rects.append(rect.inflate(60, 16))
        if hint:
            self._centered(screen, self._small, hint, GREY, h - 120)
        self._centered(screen, self._small, "Arrows + Enter, or the mouse", GREY, h - 70)
        pygame.display.flip()
        return rects

    def _draw_settings(self, rows: list[Row], selected: int, back: int) -> list[pygame.Rect]:
        screen = self._screen(None)
        w, h = screen.get_size()
        self._centered(screen, self._big, "Settings", WHITE, h // 10)
        assert self._font is not None and self._small is not None, "open() first"
        rects = []
        top = h // 4
        for i, row in enumerate(rows):
            y = top + i * 90
            color = HIGHLIGHT if i == selected else WHITE
            label = self._font.render(row.label, True, color)
            value = self._font.render(f"<  {row.value}  >", True, color)
            screen.blit(label, (w // 2 - 420, y))
            screen.blit(value, (w // 2 + 20, y))
            if row.note:
                note_color = GREEN if row.note == RECOMMENDED else ORANGE
                note = self._small.render(row.note, True, note_color)
                screen.blit(note, (w // 2 + 20, y + 46))
            rects.append(pygame.Rect(w // 2 - 440, y - 8, 880, 80))
        y = top + back * 90 + 20
        rects.append(self._centered(screen, self._font, "Back", HIGHLIGHT if selected == back
                                    else WHITE, y).inflate(60, 16))  # fmt: skip
        hint = "Up/Down choose, Left/Right change (mouse: left/right click). Saved for next time."
        self._centered(screen, self._small, hint, GREY, h - 70)
        if any(r.note == FPS_WARNING for r in rows):
            warn = "More traffic than measured smooth: the picture may stutter."
            self._centered(screen, self._small, warn, ORANGE, h - 110)
        pygame.display.flip()
        return rects

    def _draw_text_screen(self, title: str, text: str) -> None:
        screen = self._screen(None)
        h = screen.get_height()
        self._centered(screen, self._big, title, WHITE, h // 3)
        self._centered(screen, self._small, text, GREY, h // 2)
        pygame.display.flip()


def _hit(rects: list[pygame.Rect], pos: tuple[int, int], default: int) -> int:
    for i, rect in enumerate(rects):
        if rect.collidepoint(pos):
            return i
    return default
