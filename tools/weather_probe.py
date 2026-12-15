"""Look at weather choices: a picture per setting, sun straight ahead (worst glare case).

    python tools/weather_probe.py   ->  logs/weather_montage.png

Each tile: name, sun altitude. Edit CASES to try more. Needs CARLA running with rendering.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASES: list[tuple[str, dict[str, float]]] = [
    ("alt30", {"sun_altitude_angle": 30}),
    ("alt40", {"sun_altitude_angle": 40}),
    ("alt50", {"sun_altitude_angle": 50}),
    (
        "alt40 rayl.06 scat1.5",
        {"sun_altitude_angle": 40, "rayleigh_scattering_scale": 0.06, "scattering_intensity": 1.5},
    ),
]


def main() -> int:
    import carla
    import numpy as np
    import pygame

    client = carla.Client("localhost", 2000)
    client.set_timeout(120)
    world = client.load_world("Town10HD_Opt")
    s = world.get_settings()
    s.synchronous_mode = True
    s.fixed_delta_seconds = 1 / 20
    world.apply_settings(s)
    sp = world.get_map().get_spawn_points()[5]
    loc = sp.location + carla.Location(z=1.5)
    bp = world.get_blueprint_library().find("sensor.camera.rgb")
    bp.set_attribute("image_size_x", "960")
    bp.set_attribute("image_size_y", "540")
    cam = world.spawn_actor(bp, carla.Transform(loc, sp.rotation))
    frames: list[Any] = []
    cam.listen(frames.append)
    tiles = []
    try:
        for name, over in CASES:
            w = carla.WeatherParameters.ClearNoon
            w.sun_azimuth_angle = sp.rotation.yaw  # sun straight ahead
            for k, v in over.items():
                setattr(w, k, v)
            world.set_weather(w)
            frames.clear()
            for _ in range(150):
                world.tick()
            img = frames[-1]
            arr = np.frombuffer(img.raw_data, dtype=np.uint8).reshape(540, 960, 4)[:, :, 2::-1]
            surf = pygame.surfarray.make_surface(arr.swapaxes(0, 1).copy())
            tiles.append((name, surf))
            print(name, "mean brightness", int(arr.mean()))
    finally:
        cam.stop()
        cam.destroy()
        s.synchronous_mode = False
        world.apply_settings(s)
    pygame.font.init()
    font = pygame.font.SysFont("arial", 28, bold=True)
    sheet = pygame.Surface((960, 540 * 2 // 1))
    cols, w, h = 2, 480, 270
    sheet = pygame.Surface((w * cols, h * ((len(tiles) + 1) // cols)))
    for i, (name, surf) in enumerate(tiles):
        small = pygame.transform.smoothscale(surf, (w, h))
        small.blit(font.render(name, True, (255, 255, 0), (0, 0, 0)), (4, 4))
        sheet.blit(small, ((i % cols) * w, (i // cols) * h))
    pygame.image.save(sheet, "logs/weather_montage.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
