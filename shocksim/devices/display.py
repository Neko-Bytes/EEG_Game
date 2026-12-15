"""The participant's screen: the driver camera full screen, a speed readout, and the
photodiode square used to measure display delay."""

from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import DisplayConfig, MirrorsConfig  # noqa: E402

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
AMBER = (255, 190, 60)


def photodiode_rect(cfg: DisplayConfig) -> tuple[int, int, int, int]:
    """(x, y, w, h) of the photodiode square in the configured corner."""
    s = cfg.photodiode_size_px
    x = 0 if cfg.photodiode_corner.endswith("left") else cfg.width_px - s
    y = 0 if cfg.photodiode_corner.startswith("top") else cfg.height_px - s
    return (x, y, s, s)


class Display:
    def __init__(
        self, cfg: DisplayConfig, title: str = "shocksim", mirrors: MirrorsConfig | None = None
    ) -> None:
        self.cfg = cfg
        self._mirror_views = mirrors.views if mirrors is not None and mirrors.enabled else {}
        self._mirror_masks: dict[str, pygame.Surface] = {}
        self.title = title
        self._screen: pygame.Surface | None = None
        self._font: pygame.font.Font | None = None
        self._pd_rect = pygame.Rect(*photodiode_rect(cfg))
        self._owns_window = True  # False when the game menu opened it (it stays open)

    def open(self) -> None:
        self._owns_window = pygame.display.get_surface() is None
        pygame.init()
        flags = pygame.HWSURFACE | pygame.DOUBLEBUF
        if self.cfg.fullscreen:
            # SCALED: fill the whole monitor even with Windows display scaling (150% etc.)
            flags |= pygame.FULLSCREEN | pygame.SCALED
        size = (self.cfg.width_px, self.cfg.height_px)
        try:
            self._screen = pygame.display.set_mode(size, flags, vsync=1)
        except pygame.error:  # vsync is not available in every display mode
            self._screen = pygame.display.set_mode(size, flags)
        pygame.display.set_caption(self.title)
        pygame.mouse.set_visible(False)
        self._font = pygame.font.SysFont("arial", 36, bold=True)
        for name, v in self._mirror_views.items():
            # white rounded glass on transparent: multiplying a picture by it cuts the corners
            mask = pygame.Surface(v.screen_px[2:], pygame.SRCALPHA)
            mask.fill((0, 0, 0, 0))
            pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=v.corner_px)
            self._mirror_masks[name] = mask

    def draw(
        self,
        bgra: bytes | None,
        speed_kmh: float,
        photodiode_on: bool,
        gear: str = "",
        hint: str = "",
        mirrors: dict[str, bytes | None] | None = None,
    ) -> None:
        """bgra: the camera image as raw BGRA bytes at the display size (see sim/ego.py)."""
        screen = self._screen
        assert screen is not None, "open() first"
        if bgra is None:
            screen.fill(BLACK)
        else:
            size = (self.cfg.width_px, self.cfg.height_px)
            screen.blit(pygame.image.frombuffer(bgra, size, "BGRA"), (0, 0))
        for name, picture in (mirrors or {}).items():
            v = self._mirror_views.get(name)
            if v is None or picture is None:
                continue
            x, y, w, h = v.screen_px
            glass = pygame.image.frombuffer(picture, (w, h), "BGRA").convert_alpha()
            glass = pygame.transform.flip(glass, True, False)  # a mirror shows it reversed
            glass.blit(self._mirror_masks[name], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            screen.blit(glass, (x, y))
        if self.cfg.show_speed and self._font is not None:
            label = f"{gear}   {speed_kmh:3.0f} km/h" if gear else f"{speed_kmh:3.0f} km/h"
            text = self._font.render(label, True, WHITE)
            bottom = self.cfg.height_px - text.get_height() - 20
            screen.blit(text, (self.cfg.width_px // 2 - text.get_width() // 2, bottom))
            if hint:
                note = self._font.render(hint, True, AMBER)
                y = bottom - note.get_height() - 10
                screen.blit(note, (self.cfg.width_px // 2 - note.get_width() // 2, y))
        if self.cfg.photodiode_enabled:
            screen.fill(WHITE if photodiode_on else BLACK, self._pd_rect)
        pygame.display.flip()

    def close(self) -> None:
        if self._owns_window:
            pygame.display.quit()
        self._screen = None
