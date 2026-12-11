"""Start the CARLA server the way this study needs it, then wait until it answers.

    python tools/start_carla.py [--root C:\\path\\to\\Carla-1.0-Win64-Shipping]

The server runs without its own preview window (-RenderOffScreen): drawing that window
cost about 15 ms per frame on the work PC. Quality comes from carla.server_quality in
config/session.yaml. The CARLA folder comes from --root or the CARLA_ROOT variable.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shocksim.config import load_config  # noqa: E402

READY_TIMEOUT_S = 180.0
POLL_EVERY_S = 3.0
STOP_WAIT_S = 3.0
# A CARLA process that does not answer this long is restarted. As long as the start-up
# wait: CARLA does not answer while it loads a big map (Town12 ~70 s).
FROZEN_CHECK_S = READY_TIMEOUT_S
SERVER_IMAGE = "CarlaUnreal-Win64-Shipping.exe"


def server_command(root: Path, quality: str, port: int) -> list[str]:
    exe = root / "CarlaUnreal.exe"
    if not exe.exists():
        raise FileNotFoundError(f"{exe} not found; is --root / CARLA_ROOT the CARLA folder?")
    return [str(exe), "-RenderOffScreen", f"-quality-level={quality}", f"-carla-rpc-port={port}"]


def wait_ready(host: str, port: int, timeout_s: float) -> str | None:
    import carla

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            client = carla.Client(host, port)
            client.set_timeout(POLL_EVERY_S)
            return client.get_world().get_map().name
        except RuntimeError:
            time.sleep(POLL_EVERY_S)
    return None


def server_process_exists() -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {SERVER_IMAGE}", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return SERVER_IMAGE.lower() in out.lower()


def stop_server() -> None:
    """Close CARLA (both the launcher and the game process) and give Windows a moment."""
    for image in (SERVER_IMAGE, "CarlaUnreal.exe"):
        subprocess.run(["taskkill", "/IM", image, "/F"], capture_output=True, check=False)
    time.sleep(STOP_WAIT_S)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--root", default=os.environ.get("CARLA_ROOT"), help="CARLA folder")
    parser.add_argument("--quality", choices=["Low", "Medium", "High", "Epic"], help="override")
    parser.add_argument("--restart", action="store_true", help="stop a running CARLA first")
    args = parser.parse_args()
    if not args.root:
        print("Set CARLA_ROOT or pass --root with the CARLA folder.")
        return 1
    c = load_config().session.carla
    quality = args.quality or c.server_quality
    if args.restart:
        stop_server()
    running = wait_ready(c.host, c.port, POLL_EVERY_S)
    if running is None and server_process_exists():
        print("CARLA is running but not answering; waiting a little longer...")
        running = wait_ready(c.host, c.port, FROZEN_CHECK_S)
        if running is None:
            print("CARLA seems frozen; restarting it.")
            stop_server()
    if running is not None:
        print(f"CARLA is already running (map {running}).")
        return 0
    cmd = server_command(Path(args.root), quality, c.port)
    print("starting:", " ".join(cmd))
    subprocess.Popen(cmd, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    world = wait_ready(c.host, c.port, READY_TIMEOUT_S)
    if world is None:
        print(f"CARLA did not answer within {READY_TIMEOUT_S:.0f} s.")
        return 1
    print(f"CARLA ready ({quality} quality, map {world}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
