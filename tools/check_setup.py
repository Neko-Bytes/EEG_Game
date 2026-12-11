"""Check that the work PC is ready: Python, packages, settings, CARLA, wheel, LSL streams.

    python tools/check_setup.py                 # CARLA on this PC
    python tools/check_setup.py --host 10.0.0.5 # CARLA on another PC (e.g. from the laptop)

Only reads; changes nothing on the CARLA server. Exit code 0 when every required check passes.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shocksim.config import load_config  # noqa: E402
from shocksim.core.typed import ConfigError  # noqa: E402
from shocksim.sim.connection import MapNotFoundError, resolve_map_name  # noqa: E402

results: list[tuple[str, bool, str, bool]] = []  # name, ok, detail, required


def record(name: str, ok: bool, detail: str = "", required: bool = True) -> bool:
    results.append((name, ok, detail, required))
    return ok


def check_python() -> None:
    v = sys.version_info
    record("Python 3.10 or newer", v >= (3, 10), f"{v.major}.{v.minor}.{v.micro}")


def check_packages() -> None:
    for name in ("yaml", "numpy", "pygame", "pylsl", "carla"):
        try:
            mod = importlib.import_module(name)
            record(f"package {name}", True, getattr(mod, "__version__", ""))
        except Exception as exc:  # pygame prints a banner; carla may fail on DLLs
            record(f"package {name}", False, str(exc).splitlines()[0] if str(exc) else repr(exc))


def check_config(config_dir: Path | None):
    try:
        cfg = load_config(config_dir)
        record("settings files", True, "config/session.yaml and events.yaml are valid")
        return cfg
    except ConfigError as exc:
        record("settings files", False, str(exc))
        return None


def check_carla(host: str, port: int, timeout_s: float, wanted_map: str, blueprint: str) -> None:
    try:
        import carla
    except Exception:
        record("CARLA server", False, "carla package not installed (see README)")
        return
    try:
        client = carla.Client(host, port)
        client.set_timeout(timeout_s)
        server_v = client.get_server_version()
        client_v = client.get_client_version()
        record("CARLA server reachable", True, f"{host}:{port}, server {server_v}")
        record(
            "CARLA client matches server",
            server_v == client_v,
            f"client {client_v}, server {server_v}",
        )
        maps = list(client.get_available_maps())
        try:
            record("map available", True, resolve_map_name(wanted_map, maps))
        except MapNotFoundError as exc:
            record("map available", False, str(exc))
        library = client.get_world().get_blueprint_library()
        if library.filter(blueprint):
            record("ego car model available", True, blueprint)
        else:
            cars = ", ".join(sorted(bp.id for bp in library.filter("vehicle.*"))[:40])
            record("ego car model available", False, f"{blueprint} missing; try one of: {cars}")
        current = client.get_world().get_map().name
        sync = client.get_world().get_settings().synchronous_mode
        record("server not stuck in sync mode", not sync, f"current map {current}", required=False)
    except Exception as exc:
        record("CARLA server reachable", False, f"{host}:{port}: {exc}. Is CARLA running?")


def check_wheel(device: str) -> None:
    try:
        import os

        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
    except Exception:
        record("steering wheel", False, "pygame not installed")
        return
    pygame.init()
    pygame.joystick.init()
    names = []
    for i in range(pygame.joystick.get_count()):
        js = pygame.joystick.Joystick(i)
        axes, buttons = js.get_numaxes(), js.get_numbuttons()
        names.append(f"#{i} {js.get_name()} ({axes} axes, {buttons} buttons)")
    found = any("G923" in n or "Logitech" in n for n in names)
    record(
        "Logitech G923 detected",
        found,
        "; ".join(names) or "no joysticks found (is G HUB running and the wheel in PC mode?)",
        required=(device == "g923"),
    )
    pygame.quit()


def check_lsl() -> None:
    try:
        import pylsl
    except Exception:
        record("LSL streams", False, "pylsl not installed", required=False)
        return
    streams = pylsl.resolve_streams(wait_time=2.0)
    desc = [
        f"{s.name()} ({s.type()}, {s.channel_count()} ch, {s.nominal_srate():g} Hz)"
        for s in streams
    ]
    has_eeg = any(s.type().upper() == "EEG" for s in streams)
    record(
        "EEG stream on LSL",
        has_eeg,
        "; ".join(desc) or "no LSL streams visible (turn on LSL streaming in the eego software)",
        required=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--host", default=None, help="CARLA host (default: from session.yaml)")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--config-dir", type=Path, default=None)
    parser.add_argument("--skip-lsl", action="store_true")
    args = parser.parse_args()

    check_python()
    check_packages()
    cfg = check_config(args.config_dir)
    if cfg is not None:
        c = cfg.session.carla
        check_carla(
            args.host or c.host, args.port or c.port, c.timeout_s, c.map, cfg.session.ego.blueprint
        )
        check_wheel(cfg.session.controls.device)
    if not args.skip_lsl:
        check_lsl()

    width = max(len(r[0]) for r in results)
    for name, ok, detail, required in results:
        tag = "PASS" if ok else ("FAIL" if required else "WARN")
        print(f"[{tag}] {name.ljust(width)}  {detail}")
    failed = [r for r in results if not r[1] and r[3]]
    print()
    if failed:
        print(f"{len(failed)} required check(s) failed.")
    else:
        print("All required checks passed.")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
