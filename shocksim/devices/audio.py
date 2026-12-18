"""Driving sounds: engine loops at several rpm, road rumble, wind, tyre screech, city
ambience and the cars around you, all played as endless loops whose volumes
core/sound_mix.py and core/traffic_mix.py set every frame.

With a recorded pack (assets/sounds/<pack>/pack.yaml, core/sound_pack.py) the engine loops
are the nearest recordings resampled to each rpm; anything the pack lacks, and the whole
`synth` pack, is synthesised when the drive starts.

Every loop repeats without a click: recordings get their tail faded into their head,
synthesised tones have a whole number of cycles per loop and synthesised noise is shaped in
the frequency domain (FFT), which makes it periodic by construction.
"""

from __future__ import annotations

import logging
import math
import os
from pathlib import Path

import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from ..config import REPO_ROOT, SoundConfig  # noqa: E402
from ..core.sound_mix import AMBIENCE, ROAD, TYRES, WIND  # noqa: E402
from ..core.sound_pack import SYNTH, Pack, parse_pack, pick_source  # noqa: E402

log = logging.getLogger(__name__)

ENGINE_LOOP_S = 1.0
NOISE_LOOP_S = 4.0
AMBIENCE_LOOP_S = 8.0
LOOP_FADE_S = 0.15  # a recording's tail is faded into its head over this long
MAX_LOOP_S = 12.0  # longer recordings are cut here
SOUND_DIR = REPO_ROOT / "assets" / "sounds"
TRAFFIC = "traffic"
CAR_PITCHES = [1.0, 0.88, 1.12, 0.8, 1.2, 0.94, 1.06, 0.84, 1.16, 0.97, 1.03, 0.9]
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


def load_pack(name: str, folder: Path = SOUND_DIR) -> Pack | None:
    """The pack called `name`, or None for `synth` and for a pack that cannot be read."""
    if name == SYNTH:
        return None
    path = folder / name / "pack.yaml"
    try:
        import yaml

        return parse_pack(name, yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("sound pack %s: %s; using synthesised sound", name, exc)
        return None


def load_mono(path: Path) -> np.ndarray:
    """A sound file as mono floats at the mixer's rate (pygame converts when loading)."""
    stereo = pygame.sndarray.array(pygame.mixer.Sound(str(path))).astype(np.float64)
    mono = stereo.mean(axis=1) if stereo.ndim == 2 else stereo
    return mono[: int(pygame.mixer.get_init()[0] * MAX_LOOP_S)] / 32768.0


def resample(x: np.ndarray, ratio: float) -> np.ndarray:
    """Play x `ratio` times faster (higher pitch, shorter)."""
    positions = np.arange(0, len(x) - 1, ratio)
    return np.interp(positions, np.arange(len(x)), x)


def seamless(x: np.ndarray, rate: int) -> np.ndarray:
    """x as an endless loop: its tail fades (equal power) into its start, so no click."""
    f = min(int(rate * LOOP_FADE_S), len(x) // 3)
    if f < 2:
        return x
    t = np.linspace(0.0, math.pi / 2, f)
    out = x[:-f].copy()
    out[:f] = out[:f] * np.sin(t) + x[-f:] * np.cos(t)
    return out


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
        pack = load_pack(self.cfg.pack)
        cache: dict[str, np.ndarray] = {}

        def recorded(file: str | None) -> np.ndarray | None:
            if pack is None or not file:
                return None
            if file not in cache:
                try:
                    cache[file] = load_mono(SOUND_DIR / pack.name / file)
                except (pygame.error, FileNotFoundError, ValueError) as exc:
                    log.warning("sound %s/%s: %s; synthesised instead", pack.name, file, exc)
                    return None
            return cache[file]

        loops: dict[str, np.ndarray] = {}
        for i, rpm in enumerate(self.cfg.engine_layers_rpm):
            wave = None
            if pack is not None and pack.engine:
                src, ratio = pick_source(rpm, pack.engine)
                base = recorded(src.file)
                if base is not None:
                    wave = _normal(seamless(resample(base, ratio), rate))
            loops[f"engine{i}"] = wave if wave is not None else engine_loop(rpm, rate, rng)
        n = int(rate * NOISE_LOOP_S)
        road = recorded(pack.road if pack else None)
        loops[ROAD] = (
            _normal(seamless(road, rate))
            if road is not None
            else shaped_noise(n, rate, 30, 500, 1.0, rng)
        )
        loops[WIND] = shaped_noise(n, rate, 250, 2500, 0.3, rng)
        loops[TYRES] = screech_loop(rate, rng)
        city = recorded(pack.ambience if pack else None)
        loops[AMBIENCE] = (
            _normal(seamless(city, rate)) if city is not None else ambience_loop(rate, rng)
        )
        car = recorded(pack.traffic if pack else None)
        for i in range(self.cfg.traffic_voices):  # each nearby car: its own pitch, so no phasing
            pitch = CAR_PITCHES[i % len(CAR_PITCHES)]
            if car is not None:
                loops[f"{TRAFFIC}{i}"] = _normal(seamless(resample(car, pitch), rate))
            else:
                loops[f"{TRAFFIC}{i}"] = engine_loop(1300 * pitch, rate, rng)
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

    def set_traffic(self, volumes: list[tuple[float, float]]) -> None:
        """(left, right) volume of each nearby-car voice, nearest car first."""
        for i, (left, right) in enumerate(volumes):
            name = f"{TRAFFIC}{i}"
            channel = self._channels.get(name)
            if channel is None:
                continue
            mono = self._volume[name] + ((left + right) / 2 - self._volume[name]) * FADE_PER_FRAME
            self._volume[name] = mono
            total = left + right
            share = left / total if total > 1e-6 else 0.5
            channel.set_volume(2 * mono * share, 2 * mono * (1.0 - share))

    def close(self) -> None:
        if self._channels:
            pygame.mixer.stop()
            self._channels.clear()
            self._sounds.clear()
