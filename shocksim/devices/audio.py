"""Driving sounds, synthesised when the drive starts (no sound files): engine loops at
several rpm, road rumble, wind, tyre screech and city ambience, all played as endless
loops whose volumes core/sound_mix.py sets every frame.

Every loop repeats without a click: tones have a whole number of cycles per loop and
noise is shaped in the frequency domain (FFT), which makes it periodic by construction.
"""

from __future__ import annotations

import logging
import math
import os

import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import SoundConfig  # noqa: E402
from ..core.sound_mix import AMBIENCE, ROAD, TYRES, WIND  # noqa: E402

log = logging.getLogger(__name__)

ENGINE_LOOP_S = 1.0
NOISE_LOOP_S = 4.0
AMBIENCE_LOOP_S = 8.0
FADE_PER_FRAME = 0.25  # volumes move this share towards their target each frame (no zipper)


def shaped_noise(
    n: int, rate: int, low_hz: float, high_hz: float, tilt: float, rng: np.random.Generator
) -> np.ndarray:
    """Periodic noise of n samples between low_hz and high_hz; tilt 1 = darker (1/f)."""
    spectrum = np.fft.rfft(rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / rate)
    band = np.clip((freqs - low_hz * 0.7) / (low_hz * 0.3 + 1e-9), 0, 1) * np.clip(
        (high_hz * 1.3 - freqs) / (high_hz * 0.3), 0, 1
    )
    shape = band / np.maximum(freqs, low_hz) ** tilt
    return _normal(np.fft.irfft(spectrum * shape, n))


def engine_loop(rpm: float, rate: int, rng: np.random.Generator) -> np.ndarray:
    """A four-cylinder at rpm: firing tone (2 per revolution) with harmonics, a half-order
    rumble, a little pulse per firing and some mechanical noise."""
    n = int(rate * ENGINE_LOOP_S)
    t = np.arange(n) / rate
    firing = max(1, round(rpm / 60.0 * 2.0 * ENGINE_LOOP_S)) / ENGINE_LOOP_S
    half = max(1, round(rpm / 60.0 * ENGINE_LOOP_S)) / ENGINE_LOOP_S
    sig = 0.55 * np.sin(2 * math.pi * half * t)
    for k in range(1, 9):
        sig += (1.0 / k**0.9) * np.sin(2 * math.pi * k * firing * t + rng.uniform(0, 6.28))
    pulse = 0.75 + 0.25 * (0.5 + 0.5 * np.sin(2 * math.pi * firing * t)) ** 4
    sig = sig * pulse + 0.25 * shaped_noise(n, rate, firing * 2, firing * 8, 0.5, rng)
    return _normal(np.tanh(1.4 * _normal(sig)))  # a little grit, like an exhaust


def screech_loop(rate: int, rng: np.random.Generator) -> np.ndarray:
    n = int(rate * ENGINE_LOOP_S)
    t = np.arange(n) / rate
    wobble = (60.0 / 7.0) * np.sin(2 * math.pi * 7.0 * t)  # 7 Hz, whole cycles per loop
    tone = np.sin(2 * math.pi * 880.0 * t + wobble) + 0.4 * np.sin(4 * math.pi * 880.0 * t + wobble)
    return _normal(tone + 0.6 * shaped_noise(n, rate, 700, 3000, 0.0, rng))


def ambience_loop(rate: int, rng: np.random.Generator) -> np.ndarray:
    """Distant city: low traffic rumble that swells slowly, plus a far-off hiss."""
    n = int(rate * AMBIENCE_LOOP_S)
    t = np.arange(n) / rate
    swell = 0.7 + 0.3 * np.sin(2 * math.pi * (2.0 / AMBIENCE_LOOP_S) * t)
    rumble = shaped_noise(n, rate, 40, 600, 1.0, rng) * swell
    return _normal(rumble + 0.25 * shaped_noise(n, rate, 800, 5000, 0.5, rng))


def _normal(x: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(x))) or 1.0
    return x * (0.9 / peak)


def _sound(mono: np.ndarray) -> pygame.mixer.Sound:
    pcm = (np.clip(mono, -1.0, 1.0) * 32000).astype(np.int16)
    return pygame.sndarray.make_sound(np.ascontiguousarray(np.column_stack([pcm, pcm])))


class Audio:
    """All loops play from open() to close(); set() changes their volumes smoothly."""

    def __init__(self, cfg: SoundConfig) -> None:
        self.cfg = cfg
        self._channels: dict[str, pygame.mixer.Channel] = {}
        self._volume: dict[str, float] = {}
        self._sounds: list[pygame.mixer.Sound] = []  # kept alive while playing

    def open(self) -> None:
        if not self.cfg.enabled:
            return
        rate = self.cfg.sample_rate_hz
        try:
            if pygame.mixer.get_init():
                pygame.mixer.quit()
            pygame.mixer.init(frequency=rate, size=-16, channels=2, buffer=1024)
        except pygame.error as exc:
            log.warning("no sound: %s", exc)
            return
        rng = np.random.default_rng(7)
        loops = {
            f"engine{i}": engine_loop(r, rate, rng)
            for i, r in enumerate(self.cfg.engine_layers_rpm)
        }
        n = int(rate * NOISE_LOOP_S)
        loops[ROAD] = shaped_noise(n, rate, 30, 500, 1.0, rng)
        loops[WIND] = shaped_noise(n, rate, 250, 2500, 0.3, rng)
        loops[TYRES] = screech_loop(rate, rng)
        loops[AMBIENCE] = ambience_loop(rate, rng)
        pygame.mixer.set_num_channels(len(loops) + 4)
        for i, (name, mono) in enumerate(loops.items()):
            sound = _sound(mono)
            channel = pygame.mixer.Channel(i)
            channel.set_volume(0.0)
            channel.play(sound, loops=-1)
            self._sounds.append(sound)
            self._channels[name] = channel
            self._volume[name] = 0.0
        log.info("sound: %d loops at %d Hz", len(loops), rate)

    def set(self, engine_layers: list[float], others: dict[str, float]) -> None:
        targets = {f"engine{i}": v for i, v in enumerate(engine_layers)} | others
        for name, target in targets.items():
            channel = self._channels.get(name)
            if channel is None:
                continue
            now = self._volume[name] + (target - self._volume[name]) * FADE_PER_FRAME
            self._volume[name] = now
            channel.set_volume(now)

    def close(self) -> None:
        if self._channels:
            pygame.mixer.stop()
            self._channels.clear()
            self._sounds.clear()
