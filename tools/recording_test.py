"""Does the recording work end to end? An autopilot drive with LSL listeners attached.

    python tools/recording_test.py --seconds 60

While the car drives itself, three listeners receive the LSL streams like LabRecorder
would. At 20 s a barrier is dropped in front of the car, so there is a real collision to
log. Afterwards it prints: samples received per stream, the delay between a marker's
timestamp and its arrival, whether the files hold the same timestamps, and the
collision line. Files go to logs/rec_test/ (not data/).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import statistics
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shocksim.config import load_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def listen(name: str, got: list[tuple[Any, float, Any]], stop: threading.Event) -> None:
    from pylsl import StreamInlet, local_clock, resolve_byprop

    found = resolve_byprop("name", name, timeout=120)
    if not found:
        return
    inlet = StreamInlet(found[0])
    while not stop.is_set():
        sample, ts = inlet.pull_sample(timeout=0.2)
        if sample is not None:
            got.append((ts, local_clock(), sample))


def drop_barrier(after_s: float) -> None:
    """From a second connection: put a street barrier 6 m in front of the hero car."""
    import carla

    world = carla.Client("localhost", 2000).get_world()
    hero = None
    while hero is None:  # the drive takes a while to load
        time.sleep(1.0)
        for a in world.get_actors().filter("vehicle.*"):
            if a.attributes.get("role_name") == "hero":
                hero = a
    time.sleep(after_s)
    tf = hero.get_transform()
    ahead = tf.location + tf.get_forward_vector() * 6.0
    bp = world.get_blueprint_library().find("static.prop.streetbarrier")
    world.try_spawn_actor(
        bp, carla.Transform(carla.Location(ahead.x, ahead.y, tf.location.z + 0.5), tf.rotation)
    )


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--barrier-at", type=float, default=20)
    p.add_argument("--map", default="Town10HD")
    a = p.parse_args()
    cfg = load_config().with_map(a.map)
    s = cfg.session
    rec = replace(s.recording, data_dir="logs/rec_test", csv=True, lsl=True)
    cfg = replace(
        cfg,
        session=replace(
            s,
            recording=rec,
            display=replace(s.display, fullscreen=False),
            traffic=replace(s.traffic, vehicles=10, cyclists=0, walkers=10, standing_people=0),
        ),
    )
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    stop = threading.Event()
    streams = {n: [] for n in (rec.marker_stream, rec.log_stream, rec.telemetry_stream)}
    threads = [
        threading.Thread(target=listen, args=(n, g, stop), daemon=True) for n, g in streams.items()
    ]
    for t in threads:
        t.start()
    threading.Thread(target=drop_barrier, args=(a.barrier_at,), daemon=True).start()
    from shocksim.session.runner import run_free_drive

    run_free_drive(cfg, duration_s=a.seconds, autopilot=True)
    time.sleep(1.0)
    stop.set()

    print("\n=== RESULT ===")
    for name, got in streams.items():
        lat = [(arr - ts) * 1000 for ts, arr, _ in got]
        print(
            f"{name}: {len(got)} samples"
            + (
                f", arrival delay median {statistics.median(lat):.1f} ms, max {max(lat):.1f} ms"
                if lat
                else ""
            )
        )
    marks = streams[rec.marker_stream]
    print("markers:", [m[2][0] for m in marks])
    folder = max((ROOT / "logs" / "rec_test").iterdir(), key=lambda q: q.name)
    rows = list(csv.DictReader((folder / "events.csv").open(encoding="utf-8")))
    same = len(rows) == len(marks) and all(
        abs(float(r["lsl_time_s"]) - m[0]) < 1e-3 for r, m in zip(rows, marks, strict=False)
    )
    print(f"events.csv: {len(rows)} rows, timestamps equal to the LSL stream: {same}")
    tel = list(csv.reader((folder / "telemetry.csv").open(encoding="utf-8")))[1:]
    print(f"telemetry.csv: {len(tel)} rows vs {len(streams[rec.telemetry_stream])} received")
    for g in streams[rec.log_stream]:
        d = json.loads(g[2][0])
        if d["marker"].startswith(("COLLISION", "HARD", "RED", "LANE")):
            print("incident:", d)
    print("folder:", folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
