"""The drive window's own screens: the loading screen and the Esc pause menu (Resume /
Back to launcher / Quit). Keyboard (arrows, Enter, Esc) or mouse. They share the window
with the drive's Display. Settings live in the launcher (devices/launcher.py)."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import TypeVar

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import DisplayConfig  # noqa: E402
from ..core.lsl_status import OFF, READY, LslStatus  # noqa: E402

T = TypeVar("T")

BACKGROUND = (18, 22, 30)
WHITE = (240, 240, 240)
GREY = (140, 145, 155)
HIGHLIGHT = (255, 196, 0)
MENU_FPS = 30
STATUS_COLORS = {OFF: (220, 60, 60), READY: (70, 200, 90)}  # anything else: amber
AMBER = (255, 170, 0)

ESC, CLOSED = -1, -2  # _choose results besides an item index
QUIT, RESUME, TO_MENU, RESTART = "quit", "resume", "menu", "restart"


class GameMenu:
    def __init__(
        self,
        cfg: DisplayConfig,
        title: str = "EEG Drive",
        status: Callable[[], LslStatus] | None = None,
    ) -> None:
        self.cfg = cfg
        self._status = status
        self.title = title
        self.quit_requested = False  # window closed while loading
        self._clock = pygame.time.Clock()
        self._big: pygame.font.Font | None = None
        self._font: pygame.font.Font | None = None
        self._small: pygame.font.Font | None = None

    # window -----------------------------------------------------------------------------

    def open(self) -> None:
        pygame.init()
        flags = (pygame.FULLSCREEN | pygame.SCALED) if self.cfg.fullscreen else 0
        pygame.display.set_mode((self.cfg.width_px, self.cfg.height_px), flags)
        pygame.display.set_caption(self.title)
        self._big = pygame.font.SysFont("arial", 64, bold=True)
        self._font = pygame.font.SysFont("arial", 40, bold=True)
        self._small = pygame.font.SysFont("arial", 26)

    def close(self) -> None:
        pygame.quit()

    # screens ----------------------------------------------------------------------------

    def pause(self) -> str:
        """Esc during the drive: RESUME, RESTART (fresh drive, same settings), TO_MENU or
        QUIT. Esc again resumes."""
        frozen = pygame.display.get_surface().copy()
        shade = pygame.Surface(frozen.get_size(), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 150))
        frozen.blit(shade, (0, 0))
        mouse = pygame.mouse.get_visible()
        if pygame.mixer.get_init():
            pygame.mixer.pause()  # the drive's sounds stop while paused
        choice = self._choose(
            "Paused", ["Resume", "Restart", "Back to launcher", "Quit"], "", frozen
        )
        pygame.mouse.set_visible(mouse)
        if pygame.mixer.get_init():
            pygame.mixer.unpause()
        return {ESC: RESUME, 0: RESUME, 1: RESTART, 2: TO_MENU}.get(choice, QUIT)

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
        self._draw_status(screen)
        pygame.display.flip()
        return rects

    def _draw_text_screen(self, title: str, text: str) -> None:
        screen = self._screen(None)
        h = screen.get_height()
        self._centered(screen, self._big, title, WHITE, h // 3)
        self._centered(screen, self._small, text, GREY, h // 2)
        self._draw_status(screen)
        pygame.display.flip()

    def _draw_status(self, screen: pygame.Surface) -> None:
        """LSL light in the top-left corner: a coloured dot and one line of text."""
        if self._status is None or self._small is None:
            return
        st = self._status()
        color = STATUS_COLORS.get(st.level(), AMBER)
        x, y = 28, 28
        pygame.draw.circle(screen, color, (x + 12, y + 16), 12)
        screen.blit(self._small.render(st.text(), True, WHITE), (x + 34, y))


def _hit(rects: list[pygame.Rect], pos: tuple[int, int], default: int) -> int:
    for i, rect in enumerate(rects):
        if rect.collidepoint(pos):
            return i
    return default
